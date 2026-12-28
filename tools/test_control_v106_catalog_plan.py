"""Pure catalog planner tests: synthetic candidate pins, no release or signing."""
import copy
import hashlib
import json
import unittest
import tempfile
from pathlib import Path

import plan_control_v106_catalog as plan
import replace_modbus_v103_catalog as prior
import plugin_bundle

HISTORICAL_V104 = Path(__file__).resolve().parent / "testdata/tp819-v104/plugins/connectors"


def sh(text):return hashlib.sha256(text.encode()).hexdigest()

class ControlPlanTest(unittest.TestCase):
    def setUp(self):
        self.lock=plan.base_inventory()
        self.bases={}
        for a in prior.ARCHES:
            for s in prior.STORES:
                name=prior.catalog_name(a,s);path=HISTORICAL_V104/name
                prior.verify_asset(path,self.lock['previous_assets'][name])
                prior.verify_asset(Path(str(path)+'.sig'),self.lock['previous_assets'][name+'.sig'])
                self.bases[(a,s)]=json.loads(path.read_text())
        prior.validate_baseline_structure(self.lock,self.bases)
        self.reviewed={}
        for name,(_,_,prefix,extra) in plan.SCOPE.items():
            old=next(x for x in self.bases['amd64','classic']['plugins'] if x['id']==name)
            template={k:copy.deepcopy(old[k]) for k in ('id','kind','entrypoint','args','health','identity','env','env_user','platform')}
            template['version']='1.0.2'
            if name!='fritz-aha-local':template['env']=template['env'][:-1]
            if extra:template['env_user'][extra]={'required':False,'secret':False,'default':'{}','description':'synthetic exact opt-in allowlist'}
            images={a:{'release_asset':plugin_bundle._release_image_name(name,a),
                'image_id':'sha256:'+sh('synthetic-classic-'+name+a),'manifest_id':'sha256:'+sh('synthetic-oci-'+name+a),
                'image_archive_sha256':sh('synthetic-tar-'+name+a),'image_archive_size':100} for a in prior.ARCHES}
            self.reviewed[name]={'handoff_sha256':sh('synthetic handoff '+name),'manifest_sha256':sh('synthetic manifest '+name),
                'handoff':{'id':name,'version':'1.0.2','source_commit':sh('synthetic source '+name)[:40],'template':template,'images':images},
                'manifest':{'plugin_id':name,'version':'1.0.2','name':'synthetic monitoring and opted-in control '+name,'summary':'synthetic scope only'}}
    def render(self):
        return plan.plan_catalogs(self.lock,self.bases,self.reviewed,'a'*40,self.bases['amd64','classic']['published_at']+10)
    def test_only_three_entries_changed_preserved_order_env_and_agent(self):
        before=copy.deepcopy(self.bases);result=self.render();self.assertEqual(before,self.bases)
        for key,new in result.items():
            old=before[key];self.assertEqual(len(new['plugins']),95)
            self.assertEqual([x['id'] for x in new['plugins']],[x['id'] for x in old['plugins']])
            changed=[x['id'] for x,y in zip(new['plugins'],old['plugins']) if x!=y];self.assertEqual(set(changed),set(plan.SCOPE));self.assertEqual(len(changed),3)
            for a,b in zip(new['plugins'],old['plugins']):
                if a['id'] not in plan.SCOPE:self.assertEqual(a,b);continue
                self.assertEqual(a['env'],b['env']);self.assertEqual(a['identity'],b['identity']);self.assertEqual(a['health'],b['health']);self.assertEqual(a['platform']['network_alias'],b['platform']['network_alias'])
                _,_,prefix,extra=plan.SCOPE[a['id']]
                self.assertEqual(a['env_user'][prefix+'_ALLOWED_CIDRS'],b['env_user'][prefix+'_ALLOWED_CIDRS'])
                if extra:self.assertEqual(a['env_user'][extra]['default'],'{}');self.assertIs(a['env_user'][extra]['required'],False)
                self.assertEqual(a['image_id'],self.reviewed[a['id']]['handoff']['images'][key[0]]['image_id' if key[1]=='classic' else 'manifest_id'])
            self.assertEqual(new['agent_sha256'],old['agent_sha256']);self.assertEqual(new['expires_at'],old['expires_at']);self.assertEqual(new['release_tag'],plan.PROPOSED_TAG)
    def test_missing_candidate_rejected(self):
        del self.reviewed['sonoff-local'];self.assertRaises(ValueError,self.render)
    def test_never_copy_example_fixed_cidr(self):
        self.reviewed['fritz-aha-local']['handoff']['template']['env'][-1]='FRITZ_ALLOWED_CIDRS=192.0.2.10/32';self.assertRaises(ValueError,self.render)
    def test_default_enabled_control_rejected(self):
        self.reviewed['sonoff-local']['handoff']['template']['env_user']['SONOFF_CONTROL_ASSETS']['default']='{"b":"permit"}';self.assertRaises(ValueError,self.render)
    def test_unexpected_env_rejected(self):
        self.reviewed['shelly-local']['handoff']['template']['env_user']['EXTRA']={'required':False};self.assertRaises(ValueError,self.render)
    def test_reused_archive_rejected(self):
        old=next(x for x in self.bases['amd64','classic']['plugins'] if x['id']=='shelly-local');self.reviewed['shelly-local']['handoff']['images']['amd64']['image_archive_sha256']=old['image_archive_sha256'];self.assertRaises(ValueError,self.render)
    def test_old_modbus_draft_not_a_base(self):
        self.bases['amd64','classic']['release_tag']='plugin-connectors-v1.0.5';self.assertRaises(ValueError,self.render)
    def test_exact_retained_inventory_no_partial_or_changed_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);lock=copy.deepcopy(self.lock)
            for n,pin in lock['previous_assets'].items():
                if n.endswith('.tar') or n.startswith('tp-agent-linux-'):
                    raw=('synthetic retained '+n).encode();(root/n).write_bytes(raw);pin.update(sha256=hashlib.sha256(raw).hexdigest(),size=len(raw))
            for name,r in self.reviewed.items():
                for a,im in r['handoff']['images'].items():
                    raw=('synthetic candidate '+name+a).encode();(root/im['release_asset']).write_bytes(raw)
                    im.update(image_archive_sha256=hashlib.sha256(raw).hexdigest(),image_archive_size=len(raw))
            self.assertEqual(plan.verify_image_inventory(lock,self.reviewed,root),{'candidate_archives':6,'retained_archives':184,'retained_agents':2})
            keep=next(n for n in lock['previous_assets'] if n.endswith('.tar') and not any(i in n for i in plan.SCOPE))
            (root/keep).write_bytes(b'changed');self.assertRaises(ValueError,plan.verify_image_inventory,lock,self.reviewed,root)
            (root/keep).unlink();self.assertRaises(ValueError,plan.verify_image_inventory,lock,self.reviewed,root)
    def test_malformed_pin_rejected(self):
        self.reviewed['shelly-local']['handoff_sha256']='';self.assertRaises(ValueError,self.render)

if __name__=='__main__':unittest.main()
