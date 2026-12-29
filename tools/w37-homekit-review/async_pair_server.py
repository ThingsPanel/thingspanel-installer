"""Base review driver using narrowly scoped Pair Setup handler."""
from pyhap.hap_protocol import HAPServerProtocol
from pyhap.hap_server import HAPServer
from pair_handler import ScopedPairHandler
class PairProtocol(HAPServerProtocol):
    def connection_made(self,transport):
        super().connection_made(transport);self.handler=ScopedPairHandler(self.accessory_driver,self.peername)
class PairServer(HAPServer):
    async def async_start(self,loop):
        self.loop=loop
        self.server=await loop.create_server(lambda:PairProtocol(loop,self.connections,self.accessory_handler),*self._addr_port)
        self.async_cleanup_connections()
