"""Synthetic full-release rehearsal. No production key, upload, or activation."""
import copy
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import build_incremental_connector_catalog as build
import plugin_bundle
import plugin_catalog
import publish_mihome_release as publish


class IncrementalReleaseTests(unittest.TestCase):
    def test_full_baseline_and_draft_preflight(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            images, repos, signed = (root / n for n in ('images', 'repos', 'signed'))
            for path in (images, repos, signed):
                path.mkdir()
            key, trust = root / 'key.pem', root / 'trust.pem'
            subprocess.run(['openssl','ecparam','-name','prime256v1','-genkey','-noout','-out',str(key)],check=True,capture_output=True)
            subprocess.run(['openssl','pkey','-in',str(key),'-pubout','-out',str(trust)],check=True,capture_output=True)

            def sign(path):
                subprocess.run(['openssl','dgst','-sha256','-sign',str(key),'-out',str(path)+'.sig',str(path)],check=True,capture_output=True)

            real_root = build.ROOT
            # Independently check current production baselines against the shipped trust root.
            import sys
            sys.path.insert(0, str(real_root / 'config/native'))
            import update
            production_trust = root / 'production.pem'
            production_trust.write_bytes(update.PLUGIN_TRUST_PEM)
            baseline_dir = root / 'plugins/connectors'
            baseline_dir.mkdir(parents=True)
            originals = {}
            for arch in ('amd64','arm64'):
                agent = images / ('tp-agent-linux-' + arch)
                agent.write_bytes(('synthetic-agent-' + arch).encode())
                for suffix in ('','-containerd'):
                    name = f'catalog-linux-{arch}{suffix}.json'
                    cat = plugin_catalog.load_verified(real_root / 'plugins/connectors' / name, production_trust)
                    self.assertGreaterEqual(len(cat['plugins']), 51)
                    # The rehearsal fixture remains the original 51-entry prefix after live activation.
                    cat['plugins'] = cat['plugins'][:51]
                    cat['release_tag'] = 'plugin-connectors-v1.0.1'
                    originals[name] = copy.deepcopy(cat['plugins'])
                    # Replace only fixture image/Agent payload digests; production originals remain untouched.
                    for entry in cat['plugins']:
                        file = images / plugin_bundle._release_image_name(entry['id'], arch)
                        file.write_bytes(('baseline-fixture-' + file.name).encode())
                        entry['image_archive_sha256'] = build.digest(file)
                        if 'image_archive_size' in entry:
                            entry['image_archive_size'] = file.stat().st_size
                    cat['agent_sha256'] = build.digest(agent)
                    cat['published_at'] = 1
                    target = baseline_dir / name
                    target.write_text(json.dumps(cat))
                    sign(target)

            reviewed = json.loads((real_root / 'packaging/mihome-release.json').read_text())
            names = [(name, item['label']) for name, item in reviewed['connectors'].items()]
            plan = root / 'release.tsv'
            plan.write_text(''.join(f'{name}\t{label}\tsynthetic fixture\n' for name, label in names))
            self.assertEqual(len(names), 18)
            template = dict(id='open-meteo',version='1.0.0',kind='service',entrypoint='/app',args=[],
                image_id='sha256:'+'0'*64,env=['CONNECTOR_SERVICE_IDENTIFIER=open-meteo','CONNECTOR_INSTANCE_ID=open-meteo-1','THINGSPANEL_BACKEND_URL=http://backend:9999','TP_MQTT_BROKER=tcp://mosquitto:1883'],
                health=dict(port=9001,path='/health'),identity=dict(token_env='TP_PLUGIN_RUNTIME_TOKEN'),
                platform=dict(binding='none',service_identifier='open-meteo',http_port=9001,service_plugin=dict(name='open-meteo',service_type=2,config=dict(sub_topic_prefix='plugin/open-meteo/',http_address='{alias}:{http_port}'))))
            for name, label in names:
                repo_name, source_path = build.source_location(name)
                target = repos / repo_name / source_path
                target.mkdir(parents=True, exist_ok=True)
                raw = json.dumps(template).replace('open-meteo', name)
                (target / 'plugin-catalog-entry.example.json').write_text(raw)
                for arch in ('amd64','arm64'):
                    self.archive(images / build.asset(name,arch), name, arch)
            args = SimpleNamespace(plan=plan, repos=repos, images=images,
                lock=root/'lock.json', out=signed, trust_root=trust, installer_commit='b'*40)

            def git(argv, **kwargs):
                return 'a'*40+'\n' if argv[-2:] == ['rev-parse','HEAD'] else ''

            with patch.object(build.subprocess, 'check_output', side_effect=git), patch.object(build,'ROOT',root):
                build.prepare(args)
                lock = json.loads(args.lock.read_text())
                self.assertEqual(lock['connectors']['xiaomi']['source_path'], 'service-connector')
                self.assertEqual(lock['connectors']['go2rtc']['repository'], 'ThingsPanel/thingspanel-adapter-go2rtc')
                build.build(args)
                for filename in originals:
                    cat = json.loads((signed / filename).read_text())
                    fixture = json.loads((baseline_dir / filename).read_text())
                    self.assertEqual(cat['plugins'][:51], fixture['plugins'])
                    self.assertEqual(len(cat['plugins']),69)
                    sign(signed / filename)
                # Same-ID additions cannot silently replace a production plugin.
                old = lock['connectors'].pop('qweather')
                lock['connectors']['modbus'] = old
                args.lock.write_text(json.dumps(lock))
                with self.assertRaises(ValueError):
                    build.build(args)
                args.lock.write_text(json.dumps({**lock,'connectors': {**{k:v for k,v in lock['connectors'].items() if k != 'modbus'},'qweather':old}}))
            for arch in ('amd64','arm64'):
                (signed / ('tp-agent-linux-'+arch)).write_bytes((images / ('tp-agent-linux-'+arch)).read_bytes())
            release_args = SimpleNamespace(signed=signed, images=images, trust_root=trust, phase='upload')
            assets = publish.collect(release_args)
            self.assertEqual(len(assets),148)
            # Exercise upload resume and exact remote 148-asset verification without any network write.
            remote = {}
            def fake_gh(*argv):
                if argv[:2] == ('release','view'):
                    return json.dumps(dict(databaseId=123,isDraft=True,tagName=publish.TAG))
                if argv[0] == 'api':
                    return json.dumps([list(remote.values())])
                if argv[:2] == ('release','upload'):
                    file = Path(argv[-1])
                    remote[file.name] = dict(name=file.name,digest='sha256:'+publish.sha(file),size=file.stat().st_size)
                    return ''
                raise AssertionError(argv)
            with patch.object(publish,'gh',side_effect=fake_gh):
                publish.main(release_args)
                self.assertEqual(len(remote),148)
                publish.main(release_args)
                remote[next(iter(remote))]['digest'] = 'sha256:'+'0'*64
                with self.assertRaises(ValueError):
                    publish.main(release_args)

    @staticmethod
    def archive(path, name, arch):
        with tarfile.open(path,'w') as tar:
            def add(name, data):
                member=tarfile.TarInfo(name);member.size=len(data);tar.addfile(member,io.BytesIO(data))
            def blob(value):
                raw=json.dumps(value).encode();sha=hashlib.sha256(raw).hexdigest();key='blobs/sha256/'+sha
                add(key,raw);return dict(digest='sha256:'+sha,size=len(raw)),key
            conf,conf_path=blob(dict(architecture=arch,os='linux',config=dict(User='65534:65534',Entrypoint=['/app'])))
            layer,layer_path=blob(dict(synthetic=True))
            manifest,_=blob(dict(config=conf,layers=[layer]))
            manifest['mediaType']='application/vnd.oci.image.manifest.v1+json'
            add('index.json',json.dumps(dict(manifests=[manifest])).encode())
            add('manifest.json',json.dumps([dict(Config=conf_path,Layers=[layer_path],RepoTags=[f'thingspanel/{name}:1.0.0-{arch}'])]).encode())


if __name__ == '__main__':
    unittest.main()
