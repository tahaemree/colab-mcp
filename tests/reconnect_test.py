import asyncio
import json

import pytest
import websockets
from fastmcp import Client, FastMCP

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
        async with asyncio.timeout(30):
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
            assert server.last_disconnect["code"] is not None
    finally:
        await proxy.cleanup()


@pytest.mark.asyncio
async def test_call_uses_current_browser_after_offline_listing():
    proxy = session.ColabSessionProxy()
    await proxy.start_proxy_server()
    app = FastMCP()
    app.mount(proxy.proxy_server)
    for middleware in proxy.middleware:
        app.add_middleware(middleware)

    async def browser(socket, label):
        async for raw in socket:
            request = json.loads(raw)
            if "id" not in request:
                continue
            method = request["method"]
            if method == "initialize":
                result = {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "Colab", "version": "1"},
                }
            elif method == "tools/list":
                result = {
                    "tools": [
                        {
                            "name": "get_cells",
                            "inputSchema": {"type": "object", "properties": {}},
                        }
                    ]
                }
            elif method == "tools/call":
                assert request["params"]["name"] == "get_cells"
                result = {
                    "content": [{"type": "text", "text": label}],
                    "structuredContent": {"cells": [label]},
                }
            else:
                result = {}
            await socket.send(
                json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result})
            )

    try:
        async with asyncio.timeout(30), Client(app) as client:
            tools = await client.list_tools()
            assert len({t.name for t in tools}) == 33
            for label in ("first", "second"):
                server = proxy.proxy_client.wss
                async with websockets.connect(
                    f"ws://localhost:{server.port}/?access_token={server.token}",
                    origin=session.COLAB,
                    subprotocols=["mcp"],
                ) as socket:
                    responder = asyncio.create_task(browser(socket, label))
                    await proxy.proxy_client.await_proxy_connection(5)
                    assert proxy.proxy_client.is_connected()
                    result = await client.call_tool("get_cells", {})
                    assert result.structured_content == {"cells": [label]}
                await responder
                async with server.connection_lock:
                    assert not proxy.proxy_client.is_connected()
    finally:
        await proxy.cleanup()


@pytest.mark.asyncio
async def test_large_browser_message_keeps_connection():
    proxy = session.ColabSessionProxy()
    await proxy.start_proxy_server()
    server = proxy.wss
    client = proxy.middleware[0].proxy_client
    try:
        async with (
            asyncio.timeout(30),
            websockets.connect(
                f"ws://localhost:{server.port}/?access_token={server.token}",
                origin=session.COLAB,
                subprotocols=["mcp"],
                max_size=None,
            ) as socket,
        ):
            request = json.loads(await socket.recv())
            await socket.send(
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": request["id"],
                        "result": {
                            "protocolVersion": request["params"]["protocolVersion"],
                            "capabilities": {"tools": {}},
                            "serverInfo": {"name": "browser", "version": "1"},
                        },
                    }
                )
            )
            await socket.recv()
            await client.await_proxy_connection()
            listing = asyncio.create_task(client.client_factory().list_tools())
            request = json.loads(await socket.recv())
            # A notebook whose outputs hold images easily passes the old 1 MiB limit.
            big = {"type": "object", "description": "x" * (3 * 1024 * 1024)}
            tool = {"name": "get_cells", "inputSchema": big}
            await socket.send(
                json.dumps(
                    {"jsonrpc": "2.0", "id": request["id"], "result": {"tools": [tool]}}
                )
            )
            assert [t.name for t in await listing] == ["get_cells"]
            assert client.is_connected()
    finally:
        await proxy.cleanup()
