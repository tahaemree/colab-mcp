"""One-shot foreground jobs for a saved Colab notebook with Drive mounted."""

import asyncio
import inspect
import json
import re

from fastmcp.exceptions import ToolError

from colab_mcp.headless import cli_job


def run_in_colab(cmd, directory, expected_boot):
    """Self-contained notebook code. No local MCP process is needed after launch."""
    import json
    import os
    import subprocess
    import time
    from pathlib import Path

    folder = Path(directory)
    if Path("/proc/sys/kernel/random/boot_id").read_text().strip() != expected_boot:
        raise RuntimeError("RUNTIME_REPLACED: command not started")
    if (
        not os.path.ismount("/content/drive")
        or not Path("/content/drive/MyDrive").is_dir()
    ):
        raise RuntimeError("Mount Google Drive first")
    folder.mkdir(parents=True, exist_ok=False)
    state = {"job_id": folder.name, "boot_id": expected_boot, "started": time.time()}

    def report(status, **details):
        state.update(status=status, **details)
        data = json.dumps(state)
        tmp = folder / "state.tmp"
        tmp.write_text(data, encoding="utf-8")
        tmp.replace(folder / "state.json")
        print("COLAB_JOB " + data, flush=True)

    with (
        (folder / "output.log").open("xb") as log,
        subprocess.Popen(
            ["/bin/bash", "-c", cmd],
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            env={**os.environ, "COLAB_JOB_DIR": str(folder)},
            start_new_session=True,
        ) as proc,
    ):
        try:
            report("running", pid=proc.pid)
            code = proc.wait()
        except KeyboardInterrupt:
            import contextlib
            import signal

            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
            report("interrupted", finished=time.time())
            raise
    report("completed" if code == 0 else "failed", exit_code=code, finished=time.time())
    if code:
        raise RuntimeError(f"Job exited with {code}. Check output.log")


def directory(job_id):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", job_id):
        raise ToolError(
            "Use a unique job_id with 1-64 letters, digits, underscores or dashes."
        )
    return f"/content/drive/MyDrive/ColabJobs/{job_id}"


class Overnight:
    def __init__(self, proxy):
        self.proxy = proxy
        self.lock = asyncio.Lock()

    async def run_overnight(
        self, cmd: str, job_id: str, cli_session: str | None = None
    ) -> dict:
        """Run Bash once in a persistent foreground cell. Mount Drive in a saved private notebook or specify an existing Google CLI session with Drive mounted for browserless execution. Save outputs under $COLAB_JOB_DIR. Check for a running report before disconnecting. No runtime guarantee."""
        folder = directory(job_id)
        if cli_session is not None:
            code = (
                inspect.getsource(run_in_colab)
                + "\nfrom pathlib import Path\n"
                + f"run_in_colab({cmd!r}, {folder!r}, "
                "Path('/proc/sys/kernel/random/boot_id').read_text().strip())"
            )
            return await cli_job(cli_session, folder, code)
        if not (self.proxy.target or "").startswith("/drive/"):
            raise ToolError(
                "Connect to a saved private /drive/ notebook. Scratchpads cannot be recovered reliably."
            )
        if self.lock.locked() or (
            self.proxy.run_task and not self.proxy.run_task.done()
        ):
            raise ToolError(
                "Another cell is pending. Check its status before submitting work."
            )
        async with self.lock:
            runtime = self.proxy.runtime
            client = runtime.client()
            await runtime.execute(
                client,
                f"""import os
if not os.path.ismount('/content/drive') or not os.path.isdir('/content/drive/MyDrive'): raise RuntimeError('Mount Google Drive first')
if os.path.lexists({folder!r}): raise FileExistsError('Job ID already used. Inspect state.json instead of rerunning.')
print('true')""",
            )
            boot = runtime.runtime_id
            if not boot or client is not runtime.client():
                raise ToolError("Cannot verify the original runtime.")
            code = (
                f"# Colab MCP overnight: {job_id}\n"
                + inspect.getsource(run_in_colab)
                + f"\nrun_in_colab({cmd!r}, {folder!r}, {boot!r})"
            )
            added = await client.call_tool(
                "add_code_cell", {"cellIndex": 0, "language": "python", "code": code}
            )
            cell_id = added.structured_content["newCellId"]
            if client is not runtime.client():
                raise ToolError(
                    "Session changed before launch. Inspect the saved cell."
                )
            run = await self.proxy.start_cell_run(cell_id)
            return {
                **run,
                "job_id": job_id,
                "directory": folder,
                "next": "Confirm COLAB_JOB running in the cell or overnight_status before disconnecting. Never resubmit on a timeout.",
            }

    async def overnight_status(
        self, job_id: str, from_drive: bool = False, cli_session: str | None = None
    ) -> dict:
        """Read last recorded report, not a liveness guarantee. Default reads notebook output without running code. cli_session downloads Drive state via Google CLI. from_drive reads state.json via a free kernel with Drive mounted."""
        folder = directory(job_id)
        if cli_session is not None:
            return await cli_job(cli_session, folder)
        runtime = self.proxy.runtime
        client = runtime.client()
        result = {"job_id": job_id, "directory": folder, "last_report": None}
        if from_drive:
            state = await runtime.execute(
                client,
                f"""from pathlib import Path
print(Path({folder!r},'state.json').read_text(encoding='utf-8'))""",
            )
            result["last_report"] = state
            result["same_runtime"] = state["boot_id"] == runtime.runtime_id
            return result
        cells = (await client.call_tool("get_cells", {})).structured_content["cells"]
        for i, cell in enumerate(cells):
            source = "".join(cell.get("source", []))
            if not source.startswith(f"# Colab MCP overnight: {job_id}\n"):
                continue
            detail = await client.call_tool(
                "get_cells",
                {"cellIndexStart": i, "cellIndexEnd": i, "includeOutputs": True},
            )
            current = detail.structured_content["cells"][0]
            if current["id"] != cell["id"]:
                raise ToolError("Notebook order changed. Check status again.")
            result["cellId"] = cell["id"]
            for output in current.get("outputs", []):
                if output.get("output_type") == "error":
                    result["error"] = output.get("ename", "Cell error")
                for line in "".join(output.get("text", [])).splitlines():
                    if line.startswith("COLAB_JOB "):
                        state = json.loads(line.removeprefix("COLAB_JOB "))
                        if state.get("job_id") == job_id:
                            result["last_report"] = state
            break
        return result
