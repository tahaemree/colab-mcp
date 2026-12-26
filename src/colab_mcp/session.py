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
import contextlib
import json
import re
import secrets
import time
import webbrowser
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack
from urllib.parse import urlsplit
from uuid import uuid4

from fastmcp import Client, FastMCP
from fastmcp.client.transports import ClientTransport
from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import Middleware, MiddlewareContext
from fastmcp.server.middleware.tool_injection import ToolInjectionMiddleware
from fastmcp.server.providers.proxy import ProxyProvider
from fastmcp.tools import Tool
from mcp.client.session import ClientSession

from colab_mcp.browser import Browser, launch
from colab_mcp.jobs import Jobs
from colab_mcp.offline import offline_tools
from colab_mcp.overnight import Overnight
from colab_mcp.runtime import RuntimeTools
from colab_mcp.websocket_server import COLAB, SCRATCH_PATH, ColabWebSocketServer

UI_CONNECTION_TIMEOUT = 60.0  # secs


class ColabTransport(ClientTransport):
    def __init__(self, wss: ColabWebSocketServer):
        self.wss = wss

    # Colab uses the initialize handshake over a stateful WebSocket.
    legacy_only = True

    @contextlib.asynccontextmanager
    async def connect_session(
        self, *, transport_options=None, **session_kwargs
    ) -> AsyncIterator[ClientSession]:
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
        self.browser = "default"
        self.last_probe = None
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
        browser: Browser = "default",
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
            self.auto_reconnect = self.can_reopen(auto_reconnect, url_only, path)
            return {
                "result": True,
                "reason": "already_connected",
                "target": self.target,
            }
        if self.connect_lock.locked() or self.wss.connection_live.is_set():
            return {"result": False, "reason": "connection_in_progress"}
        async with self.connect_lock:
            self.cancel_reconnect()
            self.browser = browser
            if self.target is not None:
                self.wss.token = secrets.token_urlsafe(24)
            if path != self.target:
                self.last_probe = None
            self.target = path
            self.auto_reconnect = self.can_reopen(auto_reconnect, url_only, path)
            url = self.connection_url()
            if url_only:
                return {"result": False, "reason": "manual_link", "url": url}
            try:
                opened = await asyncio.to_thread(launch, self.browser, url)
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

    @staticmethod
    def can_reopen(auto_reconnect, url_only, path):
        # Reopening the scratchpad URL creates a new scratch notebook, and Colab gives
        # it a new VM: files vanish and the old VM keeps running. Only reopen saved
        # notebooks, which reattach to their existing runtime.
        return auto_reconnect and not url_only and path != SCRATCH_PATH

    async def reopen(self):
        # Retry launch failures only. Never open extra tabs while awaiting consent.
        for delay in (5, 10, 20):
            await asyncio.sleep(delay)
            if (
                self.wss.connection_live.is_set()
                or not self.auto_reconnect
                or self.target == SCRATCH_PATH
            ):
                return
            with contextlib.suppress(OSError, webbrowser.Error):
                if await asyncio.to_thread(launch, self.browser, self.connection_url()):
                    return

    async def colab_status(
        self, probe_runtime: bool = False, accept_new_runtime: bool = False
    ) -> dict:
        """Report connection, requested notebook path, last disconnect and VM identity. probe_runtime runs a temporary cell to detect GPU/CPU. accept_new_runtime adopts a replacement VM after RUNTIME_REPLACED."""
        if accept_new_runtime:
            self.runtime.accept_runtime()
        info = {
            "result": self.is_connected(),
            "connection_id": self.connection_id,
            "browser": self.browser,
            "target": self.target,
            "auto_reconnect": self.auto_reconnect,
            "last_disconnect": self.wss.last_disconnect,
            "runtime_id": self.runtime.runtime_id,
            "runtime_replaced_by": self.runtime.replaced_by,
        }
        if probe_runtime and info["result"]:
            client = self.proxy_mcp_client
            data = await Jobs(self.runtime).get_runtime_info()
            cells = await client.call_tool("get_cells", {"cellIndexEnd": 2})
            ids = [c["id"] for c in cells.structured_content["cells"]]
            probe = (data["runtime_id"], data["device"], ids)
            info.update(
                runtime=", ".join(g["name"] for g in data["gpus"]) or data["device"],
                runtime_id=data["runtime_id"],
                runtime_changed=None
                if self.last_probe is None
                else self.last_probe[:2] != probe[:2],
                first_cells_match=None
                if not ids or not self.last_probe
                else self.last_probe[2] == ids,
            )
            if client is not self.proxy_mcp_client:
                raise ToolError("Session changed during probe. Check status again.")
            self.last_probe = probe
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
            data = result.structured_content or {}
            failed = result.is_error or any(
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
        except Exception:  # noqa: BLE001 - a failed transport cannot establish whether execution stopped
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
        if connection_state_changed and context.fastmcp_context is not None:
            await context.fastmcp_context.fastmcp.notify_tools_changed()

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


class ColabSessionProxy(ToolInjectionMiddleware):
    """Route each call through the selected browser session."""

    def __init__(self):
        super().__init__(tools=[])
        self._exit_stack = AsyncExitStack()
        self.sessions = {}
        self.active = "default"
        self.session_lock = asyncio.Lock()
        self.monitor = None
        self.middleware = []

    @property
    def proxy_client(self):
        return self.sessions[self.active][0]

    async def start_proxy_server(self):
        await self.select_session("default", create=True)
        self.wss = self.proxy_client.wss
        # A connection may change between calls, even without a tools/list request.
        provider = ProxyProvider(
            lambda: self.proxy_client.client_factory(), cache_ttl=0
        )
        self.proxy_server = FastMCP(
            providers=[provider],
            instructions="Select a named session before connecting to a Colab notebook.",
        )
        self.monitor = ColabProxyMiddleware(self.proxy_client)
        self.middleware = [self.monitor, self]

    @property
    def injected_tools(self):
        return self.sessions[self.active][1].injected_tools

    def get_injected_tool(self, name):
        return self.sessions[self.active][1].get_injected_tool(name)

    async def list_sessions(self) -> dict:
        """List local session names, requested targets and connection states."""
        return {
            "active": self.active,
            "sessions": {
                key: await item[0].colab_status() for key, item in self.sessions.items()
            },
        }

    async def select_session(self, name: str, create: bool = False) -> dict:
        """Select a session for subsequent tools. Explicitly create a new slot before opening another notebook."""
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", name):
            raise ToolError("Use 1-48 letters, digits, underscores or dashes.")
        async with self.session_lock:
            if name not in self.sessions:
                if not create:
                    raise ToolError("Unknown session. Use create=true.")
                self.sessions[name] = await self._create_session()
            self.active = name
            if self.monitor is not None:
                self.monitor.proxy_client = self.proxy_client
            return {"active": name, "connected": self.proxy_client.is_connected()}

    async def _create_session(self):
        stack = AsyncExitStack()
        self._exit_stack.push_async_callback(stack.aclose)
        client = ColabProxyClient(
            await stack.enter_async_context(ColabWebSocketServer())
        )
        stack.callback(client.cancel_reconnect)
        stack.callback(setattr, client, "auto_reconnect", False)
        runtime = client.runtime
        overnight = Overnight(client)
        functions = [
            self.select_session,
            self.list_sessions,
            self.close_session,
            client.open_colab_browser_connection,
            client.colab_status,
            *Jobs(runtime).tools(),
            overnight.run_overnight,
            overnight.overnight_status,
            runtime.tail_log,
            runtime.upload_file,
            runtime.download_file,
            runtime.list_files,
            runtime.upload_folder,
            runtime.sync_folder,
            client.start_cell_run,
            client.cell_run_status,
        ]
        tools = ToolInjectionMiddleware(
            tools=[Tool.from_function(fn=fn) for fn in functions]
        )
        return client, tools, stack

    async def close_session(self, name: str) -> dict:
        """Disconnect a named MCP slot. Does not terminate Colab jobs or close browser tabs."""
        async with self.session_lock:
            if name not in self.sessions:
                raise ToolError("Unknown session.")
            # Keep a valid target throughout shutdown, including while the socket drains.
            replacement = (
                await self._create_session() if len(self.sessions) == 1 else None
            )
            _, _, stack = self.sessions.pop(name)
            if replacement:
                self.sessions["default"] = replacement
            if self.active == name:
                self.active = next(iter(self.sessions))
            self.monitor.proxy_client = self.proxy_client
            await stack.aclose()
        return {"active": self.active, "closed": name}

    async def cleanup(self):
        await self._exit_stack.aclose()
