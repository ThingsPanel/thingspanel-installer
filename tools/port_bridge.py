"""TCP forwarding on isolated Docker networks only. Endpoints are fixed, never user input."""
import asyncio

PORTS = {8080:'frontend',19090:'frontend',1502:'frontend',5432:'postgres',6379:'redis',9999:'backend',8000:'thingsvis-server',3000:'thingsvis-studio',1883:'broker-owner'}

async def pipe(source,sink):
    while data:=await source.read(65536):
        sink.write(data)
        await sink.drain()
    if sink.can_write_eof():
        sink.write_eof()

async def forward(client,output):
    port=output.get_extra_info('sockname')[1]
    upstream=None
    try:
        reader,upstream=await asyncio.wait_for(asyncio.open_connection(PORTS[port],port),5)
        await asyncio.gather(pipe(client,upstream),pipe(reader,output))
    except (TimeoutError,OSError):
        pass
    finally:
        output.close()
        if upstream:upstream.close()

async def run():
    servers=[await asyncio.start_server(forward,'0.0.0.0',p) for p in PORTS]
    await asyncio.gather(*(server.serve_forever() for server in servers))

if __name__=='__main__':
    asyncio.run(run())
