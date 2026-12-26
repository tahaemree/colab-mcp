"""Submit real kernel work to an existing Google Colab CLI session."""

import asyncio
import inspect
import json
import re
import sys

from fastmcp.exceptions import ToolError


def _bridge():
    """Runs inside Linux/WSL. Keep code out of argv and CLI login prompts."""
    import os
    import subprocess
    import sys
    import tempfile
    from pathlib import Path

    session, remote = sys.argv[1:]
    os.environ["BROWSER"] = "false"
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "job.py"
        if remote == "-":
            path.write_bytes(sys.stdin.buffer.read())
            subprocess.run(
                ["colab", "exec", "-s", session, "--timeout", "0", "-f", str(path)],
                stdin=subprocess.DEVNULL,
                check=True,
            )
        else:
            subprocess.run(
                ["colab", "download", "-s", session, remote, str(path)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                check=True,
                timeout=25,
            )
            if path.stat().st_size <= 4096:
                print("COLAB_JOB " + path.read_text(encoding="utf-8"))


_PREFIX = ["wsl.exe", "-d", "Ubuntu-24.04", "--exec"] if sys.platform == "win32" else []
_pending = set()


async def _watch(session, folder, code, report):
    try:
        proc = await asyncio.create_subprocess_exec(
            *_PREFIX,
            "python3",
            "-I",
            "-c",
            inspect.getsource(_bridge) + "\n_bridge()",
            session,
            "-" if code else folder + "/state.json",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        proc.stdin.write(code.encode())
        proc.stdin.close()
        async for line in proc.stdout:
            if report.done() or not line.startswith(b"COLAB_JOB "):
                continue
            state = json.loads(line[10:])
            if (
                isinstance(state, dict)
                and state.get("job_id") == folder.split("/")[-1]
                and state.get("status")
                in ("running", "completed", "failed", "interrupted")
            ):
                report.set_result(state)
        await proc.wait()
    except (OSError, ValueError):
        pass
    finally:
        if not report.done():
            report.set_result(None)


async def cli_job(session, folder, code=""):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}", session):
        raise ToolError("Specify an existing Colab CLI session name.")
    report = asyncio.get_running_loop().create_future()
    task = asyncio.create_task(_watch(session, folder, code, report))
    _pending.add(task)
    task.add_done_callback(_pending.discard)
    done, _ = await asyncio.wait([report], timeout=30)
    if not done or not report.result():
        command = " ".join([*_PREFIX, "colab sessions"])
        raise ToolError(
            f"No confirmed report. Check '{command}', Drive mount and {folder}/state.json. "
            "The job may still start or be running. Do not resubmit."
        )
    state = report.result()
    return {
        "job_id": state["job_id"],
        "directory": folder,
        "cli_session": session,
        "last_report": state,
    }
