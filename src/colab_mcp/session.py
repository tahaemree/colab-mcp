# Copyright 2026 Google Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import asyncio
from collections.abc import AsyncIterator
import contextlib
from contextlib import AsyncExitStack
import re
import json
import time
from urllib.parse import urlsplit
from uuid import uuid4
from fastmcp import Client
from fastmcp.exceptions import ToolError
from colab_mcp.offline import offline_tools
from fastmcp.client.transports import ClientTransport
from colab_mcp.runtime import RuntimeTools
from colab_mcp.jobs import Jobs
from fastmcp.server.middleware import Middleware, MiddlewareContext
from fastmcp.server.middleware.tool_injection import ToolInjectionMiddleware
from fastmcp.server.proxy import FastMCPProxy
from fastmcp.tools.tool import Tool
from mcp.client.session import ClientSession
import webbrowser

from colab_mcp.websocket_server import ColabWebSocketServer, COLAB, SCRATCH_PATH

UI_CONNECTION_TIMEOUT = 60.0  # secs


class ColabTransport(ClientTransport):
    def __init__(self, wss: ColabWebSocketServer):
        self.wss = wss

    @contextlib.asynccontextmanager
    async def connect_session(self, **session_kwargs) -> AsyncIterator[ClientSession]:
        async with ClientSession(
            self.wss.read_stream, self.wss.write_stream, **session_kwargs
        ) as session:
            yield session

    def __repr__(self) -> str:
        return "<ColabSessionProxyTransport>"


class ColabProxyClient:
    def __init__(self, wss: ColabWebSocketServer):
        self.wss = wss
        self.stubbed_mcp_client = Client(offline_tools())
        self.proxy_mcp_client: Client | None = None
        self._ready = asyncio.Event()
        self.wss.run_session = self.run_session
        self.run_task: asyncio.Task | None = None
        self.run_info = {}
        self.runtime = RuntimeTools(self)
        self.target = None
        self.connection_id = None
        self.reconnect_task = None
        self.auto_reconnect = False
        self.connect_lock = asyncio.Lock()

    def connection_url(self):
        return f"{COLAB}{self.target}#mcpProxyToken={self.wss.token}&mcpProxyPort={self.wss.port}"

    async def open_colab_browser_connection(
        self,
        notebook: str | None = None,
        timeout: float = UI_CONNECTION_TIMEOUT,
        url_only: bool = False,
        auto_reconnect: bool = True,
    ) -> dict:
        """Connect using a Drive ID or Colab URL. Omit for scratchpad. url_only returns a private link for any browser without opening one. Timeout in seconds."""
        path = notebook_path(notebook)
        if not 0 <= timeout <= 600:
            raise ToolError("Timeout must be between 0 and 600 seconds.")
        if self.is_connected():
            if notebook is not None and path != self.target:
                return {
                    "result": False,
                    "reason": "another_notebook_connected",
                    "target": self.target,
                }
            self.auto_reconnect = auto_reconnect and not url_only
            return {
                "result": True,
                "reason": "already_connected",
                "target": self.target,
            }
        if self.connect_lock.locked() or self.wss.connection_live.is_set():
            return {"result": False, "reason": "connection_in_progress"}
        async with self.connect_lock:
            self.cancel_reconnect()
            self.target = path
            self.auto_reconnect = auto_reconnect and not url_only
            url = self.connection_url()
            if url_only:
                return {"result": False, "reason": "manual_link", "url": url}
            try:
                opened = await asyncio.to_thread(webbrowser.open_new, url)
            except (OSError, webbrowser.Error):
                opened = False
            if not opened:
                return {"result": False, "reason": "browser_failed"}
            await self.await_proxy_connection(timeout)
            connected = self.is_connected()
            return {
                "result": connected,
                "reason": "connected" if connected else "timeout",
                "target": path,
            }

    def cancel_reconnect(self):
        if self.reconnect_task:
            self.reconnect_task.cancel()
            self.reconnect_task = None

    async def reopen(self):
        # Give a reloading tab priority. Never replay a cell or a shell command.
        await asyncio.sleep(5)
        if not self.wss.connection_live.is_set() and self.auto_reconnect:
            with contextlib.suppress(OSError, webbrowser.Error):
                await asyncio.to_thread(webbrowser.open_new, self.connection_url())

    async def colab_status(self, probe_runtime: bool = False) -> dict:
        """Report connection and requested notebook path, not a verified browser tab ID. probe_runtime runs a temporary Python cell to detect GPU/CPU."""
        info = {
            "result": self.is_connected(),
            "connection_id": self.connection_id,
            "target": self.target,
            "auto_reconnect": self.auto_reconnect,
        }
        if probe_runtime and info["result"]:
            info["runtime"] = await self.runtime.hardware()
        return info

    async def start_cell_run(self, cellId: str) -> dict:
        """Start one long cell run. Poll cell_run_status with its run_id. Never retry blindly."""
        if not self.is_connected():
            raise ToolError("Call open_colab_browser_connection first.")
        if self.run_task and not self.run_task.done():
            raise ToolError("A tracked run is pending. Check cell_run_status.")
        self.run_info = {"run_id": uuid4().hex, "cellId": cellId, "status": "pending"}
        self.started = time.monotonic()
        self.run_task = asyncio.create_task(
            self._run_cell(self.proxy_mcp_client, cellId)
        )
        return dict(self.run_info)

    async def _run_cell(self, client, cell_id):
        try:
            result = await client.call_tool_mcp("run_code_cell", {"cellId": cell_id})
            data = result.structuredContent or {}
            failed = result.isError or any(
                output.get("output_type") == "error"
                for output in data.get("outputs", [])
            )
            self.run_info.update(
                status="error" if failed else "completed",
                result=data
                or [
                    block.model_dump(mode="json", exclude_none=True)
                    for block in result.content
                ],
            )
        except Exception:
            self.run_info.update(
                status="unknown", message="Check Colab outputs before retrying."
            )
        finally:
            self.run_info["elapsed_seconds"] = round(time.monotonic() - self.started, 2)

    async def cell_run_status(
        self, run_id: str | None = None, offset: int = 0, limit: int = 8192
    ) -> dict:
        """Latest tracked call. Pending includes queue time. Inspect the result for Python errors."""
        if run_id and run_id != self.run_info.get("run_id"):
            raise ToolError("Unknown or superseded run ID.")
        if not self.run_info:
            return {"status": "idle"}
        if self.run_info["status"] == "pending":
            return dict(
                self.run_info, elapsed_seconds=round(time.monotonic() - self.started, 2)
            )
        if offset < 0 or not 1 <= limit <= 32768:
            raise ToolError("Invalid output page.")
        info = dict(self.run_info)
        if "result" in info:
            output = json.dumps(info["result"], ensure_ascii=False)
            if offset or len(output) > limit:
                info.pop("result")
                info.update(
                    output_page=output[offset : offset + limit],
                    total_chars=len(output),
                    next_offset=offset + limit
                    if offset + limit < len(output)
                    else None,
                )
        return info

    def is_connected(self):
        return self.wss.connection_live.is_set() and self.proxy_mcp_client is not None

    async def await_proxy_connection(self, timeout=UI_CONNECTION_TIMEOUT):
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(self._ready.wait(), timeout=timeout)

    def client_factory(self):
        if self.is_connected():
            return self.proxy_mcp_client
        # return a client mapped to a stubbed mcp server if there is no session proxy
        return self.stubbed_mcp_client

    async def run_session(self):
        # The socket handler cancels this task on disconnect, including during setup.
        self.cancel_reconnect()
        async with Client(ColabTransport(self.wss)) as client:
            self.connection_id = uuid4().hex
            self.proxy_mcp_client = client
            self._ready.set()
            try:
                await asyncio.Future()
            finally:
                self._ready.clear()
                self.connection_id = None
                self.proxy_mcp_client = None
                if self.run_task:
                    self.run_task.cancel()
                    await asyncio.gather(self.run_task, return_exceptions=True)
                    self.run_task = None
                    self.run_info = {}
                if self.auto_reconnect and self.target:
                    self.reconnect_task = asyncio.create_task(self.reopen())


class ColabProxyMiddleware(Middleware):
    def __init__(self, proxy_client: ColabProxyClient):
        self.proxy_client = proxy_client
        self.last_message_connected = self.proxy_client.is_connected()

    async def on_message(self, context: MiddlewareContext, call_next):
        """
        Check for a change to Colab session connectivity on any communication with this MCP server and
        notify the client when the connectivity status has changed.
        """
        result = await call_next(context)

        connected = self.proxy_client.is_connected()
        connection_state_changed = connected != self.last_message_connected
        self.last_message_connected = connected
        if connection_state_changed:
            await context.fastmcp_context.send_tool_list_changed()

        return result


def notebook_path(notebook: str | None) -> str:
    if notebook is None:
        return SCRATCH_PATH
    if re.fullmatch(r"[a-zA-Z0-9_-]+", notebook):
        return "/drive/" + notebook
    url = urlsplit(notebook)
    if url.scheme == "https" and url.netloc in (
        "colab.research.google.com",
        "colab.google.com",
    ):
        if re.fullmatch(r"/drive/[a-zA-Z0-9_-]+", url.path):
            return url.path
        if re.fullmatch(
            r"/github/[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+/blob/[a-zA-Z0-9_./-]+[.]ipynb",
            url.path,
        ) and not {"..", "."}.intersection(url.path.split("/")):
            return url.path
    raise ToolError(
        "Use a Drive file ID or an HTTPS Colab /drive/ or /github/ notebook URL."
    )


class ColabSessionProxy:
    def __init__(self):
        self._exit_stack = AsyncExitStack()
        self.proxy_server: FastMCPProxy | None = None
        # list order matters, see: https://gofastmcp.com/servers/middleware#multiple-middleware
        self.middleware: list[Middleware] = []
        self.wss: ColabWebSocketServer | None = None

    async def start_proxy_server(self):
        self.wss = await self._exit_stack.enter_async_context(ColabWebSocketServer())
        proxy_client = ColabProxyClient(self.wss)
        self.proxy_server = FastMCPProxy(
            client_factory=proxy_client.client_factory,
            instructions="Connects to a user's Google Colab session in a browser and allows for interactions with their Google Colab notebook",
        )
        self._exit_stack.callback(proxy_client.cancel_reconnect)
        self.proxy_client = proxy_client
        self.middleware.append(ColabProxyMiddleware(proxy_client))
        self.middleware.append(
            ToolInjectionMiddleware(
                tools=[
                    Tool.from_function(fn=proxy_client.open_colab_browser_connection),
                    Tool.from_function(fn=proxy_client.colab_status),
                    *(
                        Tool.from_function(fn=fn)
                        for fn in Jobs(proxy_client.runtime).tools()
                    ),
                    Tool.from_function(fn=proxy_client.runtime.tail_log),
                    Tool.from_function(fn=proxy_client.runtime.upload_file),
                    Tool.from_function(fn=proxy_client.runtime.download_file),
                    Tool.from_function(fn=proxy_client.runtime.list_files),
                    Tool.from_function(fn=proxy_client.runtime.upload_folder),
                    Tool.from_function(fn=proxy_client.runtime.sync_folder),
                    Tool.from_function(fn=proxy_client.start_cell_run),
                    Tool.from_function(fn=proxy_client.cell_run_status),
                ]
            )
        )

    async def cleanup(self):
        if hasattr(self, "proxy_client"):
            self.proxy_client.auto_reconnect = False
        await self._exit_stack.aclose()
