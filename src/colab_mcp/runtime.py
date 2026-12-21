"""Python runtime operations mediated by temporary Colab code cells."""

import asyncio
import json

from fastmcp.exceptions import ToolError


from .transfers import Transfers


class RuntimeTools(Transfers):
    def __init__(self, proxy):
        self.proxy = proxy
        self.lock = asyncio.Lock()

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
                    "code": f"exec({code!r}, {{}})",
                },
            )
            cell = {"cellId": added.structured_content["newCellId"]}
            try:
                run = await client.call_tool("run_code_cell", cell)
                outputs = run.structured_content["outputs"]
                for output in outputs:
                    if output["output_type"] == "error":
                        raise ToolError(
                            f"{output.get('ename')}: {output.get('evalue')}"
                        )
                text = "".join(
                    "".join(o["text"]) for o in outputs if o.get("name") == "stdout"
                )
                if not text.strip():
                    raise ToolError(
                        "Missing runtime response. Inspect the notebook before retrying."
                    )
                return json.loads(text.strip().splitlines()[-1])
            finally:
                await client.call_tool("delete_cell", cell)

    async def hardware(self):
        return await self.execute(
            self.client(),
            """import json, shutil, subprocess, os
def _colab_device():
    if shutil.which("nvidia-smi"):
        gpu = subprocess.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], capture_output=True, text=True)
        if gpu.returncode == 0 and gpu.stdout.strip():
            return gpu.stdout.strip()
    return "TPU" if os.getenv("COLAB_TPU_ADDR") or os.getenv("TPU_NAME") else "CPU (no GPU detected)"
print(json.dumps(_colab_device()))
del _colab_device""",
        )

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
