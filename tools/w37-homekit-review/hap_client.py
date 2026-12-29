"""Static-IP HAP controller for an explicitly provisioned synthetic/owner pairing.
No discovery, pairing changes, or persistence; caller supplies a secret from a trusted store.
"""
import asyncio
import ipaddress
import re
import uuid
from aiohomekit.characteristic_cache import CharacteristicCacheMemory
from aiohomekit.controller.ip.controller import IpController

LIGHT = "00000043-0000-1000-8000-0026BB765291"
ON = "00000025-0000-1000-8000-0026BB765291"
BRIGHTNESS = "00000008-0000-1000-8000-0026BB765291"

def validate_pairing(config, allowed, *, laboratory=False):
    required={"AccessoryIP","AccessoryPort","AccessoryPairingID","AccessoryLTPK","iOSPairingId","iOSDeviceLTSK","iOSDeviceLTPK","Connection"}
    if set(config)!=required or config["Connection"]!="IP":
        raise ValueError("Invalid static IP pairing fields")
    host=ipaddress.ip_address(config["AccessoryIP"])
    if host.version!=4 or str(host) not in allowed or not (host.is_private and not host.is_multicast and not host.is_unspecified):
        raise ValueError("Address not authorized")
    if host.is_loopback and not laboratory:
        raise ValueError("Loopback denied")
    if type(config["AccessoryPort"]) is not int or not 1024<=config["AccessoryPort"]<=65535:
        raise ValueError("Invalid port")
    if not re.fullmatch(r"[0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){5}",config["AccessoryPairingID"]):
        raise ValueError("Invalid accessory identifier")
    uuid.UUID(config["iOSPairingId"])
    for key in ["AccessoryLTPK","iOSDeviceLTSK","iOSDeviceLTPK"]:
        if not re.fullmatch("[a-fA-F0-9]{64}",config[key]):
            raise ValueError("Invalid key")
    return dict(config)

class LightClient:
    def __init__(self, config, allowed, *, laboratory=False):
        self.config=validate_pairing(config,allowed,laboratory=laboratory)
        # Deliberately never start zeroconf discovery; direct IP is fixed by operator.
        self.controller=IpController(CharacteristicCacheMemory(), None)
        self.pairing=self.controller.load_pairing("static",self.config)
        self.lock=asyncio.Lock()

    async def close(self):
        await self.pairing.close()

    async def _points(self, aid):
        if type(aid) is not int or not 1<=aid<=65535:
            raise ValueError("Invalid aid")
        data=await self.pairing.list_accessories_and_characteristics()
        matches=[s for a in data if a["aid"]==aid for s in a["services"] if s["type"].upper()==LIGHT]
        if len(matches)!=1:
            raise ValueError("Exactly one Lightbulb service required")
        pts={}
        for c in matches[0]["characteristics"]:
            key={ON:"on",BRIGHTNESS:"brightness"}.get(c["type"].upper())
            if key and "pr" in c.get("perms",[]):
                if key in pts: raise ValueError("Duplicate characteristic")
                pts[key]=(c["iid"],"pw" in c.get("perms",[]))
        if "on" not in pts: raise ValueError("No light power characteristic")
        return pts

    async def _read(self,aid,points):
        payload=await self.pairing.get_characteristics([(aid,iid) for iid,_ in points.values()])
        result={}
        for k,(iid,_) in points.items():
            item=payload.get((aid,iid),{})
            if item.get("status",0)!=0 or "value" not in item: raise RuntimeError("Characteristic read failed")
            val=item["value"]
            if k=="on":
                if type(val) is bool or (type(val) is int and val in (0,1)): val=bool(val)
                else: raise RuntimeError("Invalid power reading")
            elif type(val) is not int or not 0<=val<=100: raise RuntimeError("Invalid brightness")
            result[k]=val
        return result

    async def read(self,aid):
        async with self.lock:
            async with asyncio.timeout(20):
                return await self._read(aid,await self._points(aid))

    async def set_light_for_lab(self,aid,*,field,value):
        # Deliberately unavailable from platform callbacks; local fixture only.
        if not ipaddress.ip_address(self.config["AccessoryIP"]).is_loopback:
            raise PermissionError("Control fixture only")
        if (field=="on" and type(value) is bool) or (field=="brightness" and type(value) is int and 0<=value<=100): pass
        else: raise ValueError("Unsupported light command")
        async with self.lock:
            async with asyncio.timeout(20):
                pts=await self._points(aid)
                iid,writable=pts[field]
                if not writable: raise PermissionError("Read-only")
                result=await self.pairing.put_characteristics([(aid,iid,value)])
                if result.get((aid,iid),{}).get("status",0)!=0:
                    raise RuntimeError("Write refused")
                readback=await self._read(aid,pts)
                if readback[field]!=value: raise RuntimeError("Independent readback mismatch")
                return readback
