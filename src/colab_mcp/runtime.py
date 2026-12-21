"""Python runtime operations mediated by temporary Colab code cells."""

import asyncio
import json

from fastmcp.exceptions import ToolError

from .transfers import Transfers

BOOT = "__colab_mcp_boot__="


class RuntimeTools(Transfers):
    def __init__(self, proxy):
        self.proxy = proxy
        self.lock = asyncio.Lock()
        self.runtime_id = None
        self.replaced_by = None

    def accept_runtime(self):
        """Forget the recorded VM so the next call adopts the current one."""
        self.runtime_id = None
        self.replaced_by = None

    def client(self):
        if not self.proxy.is_connected():
            raise ToolError("Connect to a Python notebook first.")
        return self.proxy.proxy_mcp_client

    async def execute(self, client, code):
        # Always use the originating client, even if another notebook reconnects.
        async with self.lock:
            added = await client.call_tool(
                "add_code_cell",
                {
                    "cellIndex": 0,
                    "language": "python",
                    "code": (
                        "_colab_mcp_boot = open('/proc/sys/kernel/random/boot_id')"
                        ".read().strip()\n"
                        f"print({BOOT!r} + _colab_mcp_boot)\n"
                        f"if {self.runtime_id!r} in (None, _colab_mcp_boot):\n"
                        f"    exec({code!r}, {{}})\n"
                        "del _colab_mcp_boot"
                    ),
                },
            )
            cell = {"cellId": added.structured_content["newCellId"]}
            try:
                run = await client.call_tool("run_code_cell", cell)
                outputs = run.structured_content["outputs"]
                stdout = "".join(
                    "".join(o["text"]) for o in outputs if o.get("name") == "stdout"
                )
                boot = next(
                    (
                        line[len(BOOT) :]
                        for line in stdout.splitlines()
                        if line.startswith(BOOT)
                    ),
                    None,
                )
                if boot and self.runtime_id is None:
                    self.runtime_id = boot
                elif boot and boot != self.runtime_id:
                    self.replaced_by = boot
                    raise ToolError(
                        "RUNTIME_REPLACED: Colab gave this notebook a new VM "
                        f"({self.runtime_id[:8]} -> {boot[:8]}). Files and jobs on the old "
                        "VM are gone here, and the old VM may still be running and using "
                        "compute units (Runtime > Manage sessions). Nothing was run. "
                        "Call colab_status(accept_new_runtime=true) to continue on the new VM."
                    )
                for output in outputs:
                    if output["output_type"] == "error":
                        raise ToolError(
                            f"{output.get('ename')}: {output.get('evalue')}"
                        )
                text = "\n".join(
                    line for line in stdout.splitlines() if not line.startswith(BOOT)
                )
                if not text.strip():
                    raise ToolError(
                        "Missing runtime response. Inspect the notebook before retrying."
                    )
                return json.loads(text.strip().splitlines()[-1])
            finally:
                await client.call_tool("delete_cell", cell)

    async def tail_log(self, path: str, lines: int = 40) -> dict:
        """Read the last 1-500 lines (up to 32 KiB) of a Colab runtime log."""
        if not 1 <= lines <= 500:
            raise ToolError("Use 1 to 500 lines.")
        return await self.execute(
            self.client(),
            f"""import json
with open({path!r}, "rb") as _log:
    _log.seek(max(0, _log.seek(0, 2) - 32768))
    print(json.dumps(dict(text="\\n".join(_log.read().decode("utf8","replace").splitlines()[-{lines}:]))))
del _log""",
        )
