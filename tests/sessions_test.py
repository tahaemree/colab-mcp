import pytest
from fastmcp import Client, FastMCP

from colab_mcp.session import ColabSessionProxy


@pytest.mark.asyncio
async def test_routing_and_manual_links():
    proxy = ColabSessionProxy()
    await proxy.start_proxy_server()
    try:
        app = FastMCP()
        app.mount(proxy.proxy_server)
        for middleware in proxy.middleware:
            app.add_middleware(middleware)
        async with Client(app) as client:

            async def call(tool, **args):
                return (await client.call_tool(tool, args)).structured_content

            first = await call(
                "open_colab_browser_connection", url_only=True, notebook="abc"
            )
            await call("select_session", name="render", create=True)
            second = await call(
                "open_colab_browser_connection", url_only=True, notebook="def"
            )
            assert first["url"] != second["url"]
            assert (await call("colab_status"))["target"] == "/drive/def"
            assert len((await call("list_sessions"))["sessions"]) == 2
            await call("close_session", name="render")
            assert (await call("colab_status"))["target"] == "/drive/abc"
            await call("close_session", name="default")
            assert (await call("colab_status"))["target"] is None
    finally:
        await proxy.cleanup()
