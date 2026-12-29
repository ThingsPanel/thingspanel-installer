"""Loopback-only laboratory Pair Setup harness; no discovery or real accessory API.

Use upstream aiohomekit IpDiscovery SRP Pair Setup, not a local protocol rewrite.
A production enrollment requires operator-approved tenant-bound authorization and
transactional credential storage before attempting Pair Setup. This module is a
test-only feasibility exercise; must not ship as an enrollment API.
"""
import asyncio
import re
import time
from aiohomekit.characteristic_cache import CharacteristicCacheMemory
from aiohomekit.controller.ip.controller import IpController
from aiohomekit.controller.ip.discovery import IpDiscovery
from aiohomekit.zeroconf import HomeKitService
from aiohomekit.model.categories import Categories
from aiohomekit.model.feature_flags import FeatureFlags
from aiohomekit.model.status_flags import StatusFlags
from hap_client import validate_pairing

class FixtureEnrollment:
    def __init__(self, *, expected_id, port, ttl=10):
        if not re.fullmatch(r"[0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){5}",expected_id):
            raise ValueError("Invalid fixture id")
        if type(port) is not int or not 1024<=port<=65535 or not 0<ttl<=30:
            raise ValueError("Invalid fixture port or TTL")
        self.expected_id=expected_id
        self.deadline=time.monotonic()+ttl
        self.attempted=False
        self.revoked=False
        self.discovery=IpDiscovery(
            IpController(CharacteristicCacheMemory(),None),
            HomeKitService(name="synthetic-light",id=expected_id,model="fixture",
                feature_flags=FeatureFlags(0),status_flags=StatusFlags.UNPAIRED,
                config_num=1,state_num=1,category=Categories.LIGHTBULB,
                protocol_version="1.0",type="_hap._tcp.local.",
                address="127.0.0.1",addresses=["127.0.0.1"],port=port),
        )
    def revoke(self):
        self.revoked=True
    def check(self):
        if self.revoked or time.monotonic()>=self.deadline:
            raise PermissionError("Fixture enrollment denied or expired")
    async def setup(self,pin):
        self.check()
        if self.attempted:
            raise PermissionError("Fixture enrollment already consumed")
        self.attempted=True
        if not re.fullmatch(r"[0-9]{3}-[0-9]{2}-[0-9]{3}",pin):
            raise ValueError("Invalid PIN format")
        pair=None
        try:
            async with asyncio.timeout(max(.01,self.deadline-time.monotonic())):
                finish=await self.discovery.async_start_pairing("fixture")
                self.check()
                pair=await finish(pin)
                self.check()
                record=dict(pair.pairing_data)
                # The library adds duplicate address metadata; narrow exact static IP.
                record.pop("AccessoryIPs",None)
                if record["AccessoryPairingID"].lower()!=self.expected_id.lower():
                    # Pair Setup may already have changed the *fixture* accessory. Do not
                    # attempt automatic unpair/reset. Production owner must resolve uncertain completion.
                    raise PermissionError("Unexpected accessory identity after setup")
                return validate_pairing(record,["127.0.0.1"],laboratory=True)
        finally:
            if pair is not None:
                await pair.close()
            await self.discovery.close()
