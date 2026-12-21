import asyncio
import json

import pytest
import websockets

from colab_mcp import session


@pytest.mark.asyncio
async def test_timeout_then_two_browser_sessions():
    proxy = session.ColabSessionProxy()
    await proxy.start_proxy_server()
    server = proxy.wss
    client = proxy.middleware[0].proxy_client
    try:
        await client.await_proxy_connection(0.01)
        assert not client.is_connected()
        async with asyncio.timeout(8):
            connections = set()
            for i in range(2):
                async with websockets.connect(
                    f"ws://localhost:{server.port}/?access_token={server.token}",
                    origin=session.COLAB,
                    subprotocols=["mcp"],
                ) as socket:
                    request = json.loads(await socket.recv())
                    assert request["method"] == "initialize"
                    await socket.send(
                        json.dumps(
                            {
                                "jsonrpc": "2.0",
                                "id": request["id"],
                                "result": {
                                    "protocolVersion": request["params"][
                                        "protocolVersion"
                                    ],
                                    "capabilities": {"tools": {}},
                                    "serverInfo": {
                                        "name": "browser",
                                        "version": str(i),
                                    },
                                },
                            }
                        )
                    )
                    assert (
                        json.loads(await socket.recv())["method"]
                        == "notifications/initialized"
                    )
                    await client.await_proxy_connection()
                    assert client.is_connected()
                    connections.add((await client.colab_status())["connection_id"])
                    listing = asyncio.create_task(client.client_factory().list_tools())
                    request = json.loads(await socket.recv())
                    assert request["method"] == "tools/list"
                    tool = {"name": f"cell_{i}", "inputSchema": {"type": "object"}}
                    response = {
                        "jsonrpc": "2.0",
                        "id": request["id"],
                        "result": {"tools": [tool]},
                    }
                    await socket.send(json.dumps(response))
                    assert [t.name for t in await listing] == [tool["name"]]
                async with server.connection_lock:
                    assert not client.is_connected()
            assert len(connections) == 2
    finally:
        await proxy.cleanup()
