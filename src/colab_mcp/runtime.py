"""Python runtime operations mediated by temporary Colab code cells."""

import asyncio
import base64
import hashlib
import json
from pathlib import Path
from uuid import uuid4

from fastmcp.exceptions import ToolError
from fastmcp.dependencies import CurrentContext
from fastmcp.server.context import Context


class RuntimeTools:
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

    async def run_background(self, cmd: str) -> dict:
        """Run a shell command on Colab in a detached process. Returns PID and log path. Runtime resets kill jobs."""
        log = f"/content/colab-{uuid4().hex}.log"
        return await self.execute(
            self.client(),
            f"""import json, subprocess
with open({log!r}, "xb") as _log:
    _job = subprocess.Popen(["/bin/bash", "-c", {cmd!r}], stdin=subprocess.DEVNULL, stdout=_log, stderr=subprocess.STDOUT, start_new_session=True, close_fds=True)
print(json.dumps(dict(pid=_job.pid, path={log!r})))
del _job, _log""",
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

    async def upload_file(self, path: str, ctx: Context = CurrentContext()) -> dict:
        """Upload a file from ~/Downloads/ColabUploads to /content by name. Temporary cells contain file data. Use only private notebooks."""
        client = self.client()
        root = (Path.home() / "Downloads" / "ColabUploads").resolve()
        source = (root / path).resolve()
        if not source.is_relative_to(root) or not source.is_file():
            raise ToolError(f"Place the file in {root} and pass its name.")
        target = "/content/" + source.name
        part = f"/content/.upload-{uuid4().hex}"
        digest = hashlib.sha256()
        total = source.stat().st_size
        offset = 0
        with source.open("rb") as f:
            while True:
                chunk = f.read(2 * 1024 * 1024)
                if not chunk and offset:
                    break
                digest.update(chunk)
                encoded = base64.b64encode(chunk).decode("ascii")
                size = await self.execute(
                    client,
                    f"""import base64, json, os
if os.path.lexists({target!r}): raise FileExistsError({target!r})
with open({part!r}, {"ab" if offset else "xb"!r}) as _upload:
    _upload.write(base64.b64decode({encoded!r}))
    print(json.dumps(_upload.tell()))
del _upload""",
                )
                offset += len(chunk)
                if size != offset:
                    raise ToolError("Upload size mismatch.")
                await ctx.report_progress(progress=offset, total=total or 1)
                if not chunk:
                    break
        return await self.execute(
            client,
            f"""import hashlib, os, json
with open({part!r}, "rb") as _upload:
    if hashlib.file_digest(_upload, "sha256").hexdigest() != {digest.hexdigest()!r}: raise ValueError("Checksum mismatch")
os.link({part!r}, {target!r})
os.unlink({part!r})
print(json.dumps(dict(path={target!r}, size={offset}, sha256={digest.hexdigest()!r})))
del _upload""",
        )
