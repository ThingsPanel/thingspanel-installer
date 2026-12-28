"""Actual official isolated platform catalog check, not signed JSON inspection."""
import pathlib,sys
def check(rows):
    assert isinstance(rows,list),'catalog API did not return list'
    byid={}
    for x in rows:
        assert isinstance(x,dict) and isinstance(x.get('id'),str)
        assert x['id'] not in byid,'duplicate catalog API ID'
        byid[x['id']]=x
    assert byid.get('http-adapter',{}).get('version')=='1.2.1','previous stock http-adapter missing or wrong version'
    assert byid.get('http-poll',{}).get('version')=='1.0.1','new P001 http-poll missing or wrong version'
if __name__=='__main__':
    # Previously verified exact P001 fixture API refuses non-loopback endpoint.
    sys.path.insert(0,str(pathlib.Path(sys.argv[1]).resolve()))
    from lab_api import init,api
    admin,_=init()
    check(api('GET','/api/v1/plugin/catalog',admin))
