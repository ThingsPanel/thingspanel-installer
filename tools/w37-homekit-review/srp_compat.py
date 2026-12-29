"""Narrow HAP-python 4.9.2 SRP byte-width interoperability correction.
Uses upstream SRP secret math and HAP TLV/AEAD, only canonicalizes fixed-width
values; no cryptographic fallback, no password retries. Upstream implementation
and license: https://github.com/ikalchev/HAP-python (Apache-2.0).
"""
import hashlib,hmac,importlib.metadata
from pyhap.hsrp import Server
from pyhap.params import get_srp_context

class FixedWidthSRP(Server):
    def __init__(self,ctx,username,password,**kwargs):
        super().__init__(ctx,username,password,**kwargs)
        self.Bb=self.B.to_bytes(384,'big')
    def set_A(self,bytes_A):
        if len(bytes_A)!=384 or not 0<int.from_bytes(bytes_A,'big')<self.N:raise ValueError('invalid SRP A')
        self.A=int.from_bytes(bytes_A,'big');self.Ab=bytes(bytes_A)
        self.S=self._derive_premaster_secret();self.Sb=self.S.to_bytes(384,'big')
        self.Kb=self._digest(self.Sb);self.K=int.from_bytes(self.Kb,'big');self.M=self._get_M();self.HAMK=self._get_HAMK()
    def verify(self,proof):
        if self.M is None or len(proof)!=64 or not hmac.compare_digest(self.M,proof):return None
        return self.HAMK
    def session_bytes(self):
        if self.Kb is None:raise ValueError('SRP not established')
        return self.Kb

def verifier(pin,**kwargs):
    if importlib.metadata.version('HAP-python')!='4.9.2':raise RuntimeError('unreviewed HAP version')
    return FixedWidthSRP(get_srp_context(3072,hashlib.sha512,16),b'Pair-Setup',pin,**kwargs)
