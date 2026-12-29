"""Optional isolated review deployment: authenticated encrypted pairing state.
Key supplied by operator, never embedded. No symlink, scope drift or plaintext
fallback. Filesystem durability is required; stock readonly Agent must not use it.
"""
import base64,hashlib,io,json,os,secrets,stat,tempfile
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pyhap.encoder import AccessoryEncoder

class ScopedEncoder(AccessoryEncoder):
    def __init__(self,key,tenant,bridge_id,bindings):
        if not isinstance(key,bytes) or len(key)!=32 or key==bytes(32) or not tenant or not bridge_id:
            raise ValueError("explicit key and scope required")
        # AID/Device/kind/writable changes require separate migration/re-enrollment,
        # but display names are deliberately not identities.
        if len({b.aid for b in bindings})!=len(bindings):raise ValueError("duplicate aid")
        self.aad=json.dumps(['tp-hap-state-v1',tenant,bridge_id,sorted((b.aid,b.tenant,b.device,b.kind,b.writable) for b in bindings)],separators=(',',':')).encode()
        self.aes=AESGCM(key)
    def persist(self,fp,state):
        raw=io.StringIO();super().persist(raw,state)
        nonce=secrets.token_bytes(12)
        payload=nonce+self.aes.encrypt(nonce,raw.getvalue().encode(),self.aad)
        json.dump({'v':1,'ciphertext':base64.b64encode(payload).decode()},fp)
    def load_into(self,fp,state):
        raw=fp.read(262145)
        if len(raw)>262144:raise ValueError("state too large")
        obj=json.loads(raw)
        if set(obj)!={'v','ciphertext'} or obj['v']!=1:raise ValueError("encrypted state required")
        blob=base64.b64decode(obj['ciphertext'],validate=True)
        if len(blob)<29:raise ValueError("state corrupt")
        plain=self.aes.decrypt(blob[:12],blob[12:],self.aad)
        super().load_into(io.StringIO(plain.decode()),state)

def state_path(directory, name='bridge-state.json'):
    p=Path(directory)
    if p.is_symlink() or not p.is_dir():raise ValueError("private state directory required")
    st=p.stat()
    if st.st_uid!=os.getuid() or st.st_mode&0o077:raise PermissionError("state directory must be owner-only")
    f=p/name
    if f.exists() or f.is_symlink():
        st=f.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1:raise PermissionError("state file must be private regular file")
    return str(f)
