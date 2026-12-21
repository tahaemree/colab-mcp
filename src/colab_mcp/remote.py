"""Standard-library helpers sent to the Colab Python runtime."""

import json
import os
import platform
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path("/content/.colab-mcp-jobs")


def launch(cmd, queued, worker):
    folder = ROOT / f"{time.time_ns()}-{uuid.uuid4().hex}"
    folder.mkdir(parents=True, mode=0o700)
    if queued:
        (folder / "ticket").touch()
    with (folder / "output.log").open("xb") as log:
        try:
            proc = subprocess.Popen(
                [sys.executable, "-c", worker, str(folder), str(int(queued))],
                stdin=subprocess.PIPE,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            proc.stdin.write(cmd.encode())
            proc.stdin.close()
            for _ in range(100):
                if (folder / "state.json").exists():
                    return status(folder.name)
                if proc.poll() is not None:
                    raise RuntimeError("Worker failed to start")
                time.sleep(0.02)
        except Exception:
            (folder / "ticket").unlink(missing_ok=True)
            raise
    return {"id": folder.name, "path": str(folder / "output.log"), "status": "starting"}


def status(job, wait=0, stop=False):
    folder = ROOT / job
    end = time.monotonic() + wait
    while True:
        state = json.loads((folder / "state.json").read_text())
        active = state["status"] in ("queued", "running")
        if active and not Path(f"/proc/{state['supervisor']}").exists():
            state["status"] = "unknown"
            active = False
        if not active or time.monotonic() >= end:
            break
        time.sleep(0.4)
    if stop and active:
        (folder / "stop").touch()
        state["stop_requested"] = True
    state["elapsed_seconds"] = round(
        state.get("finished", time.time()) - state.get("started", state["submitted"]), 2
    )
    return state


def jobs(offset, limit):
    items = sorted(ROOT.glob("*/state.json"), reverse=True)
    return {
        "total": len(items),
        "jobs": [status(p.parent.name) for p in items[offset : offset + limit]],
    }


def metrics():
    import psutil

    ram = psutil.virtual_memory()
    disk = shutil.disk_usage("/content")
    info = {
        "python": platform.python_version(),
        "runtime_id": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
        "uptime_seconds": int(time.time() - psutil.boot_time()),
        "cpu_percent": psutil.cpu_percent(interval=0.1),
        "ram": {"used": ram.total - ram.available, "total": ram.total},
        "disk": disk._asdict(),
        "gpus": [],
    }
    if shutil.which("nvidia-smi"):
        result = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
                "--format=csv,noheader,nounits",
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=8,
        )
        for row in result.stdout.splitlines():
            fields = row.split(", ")
            if len(fields) == 5:
                info["gpus"].append(
                    dict(
                        zip(
                            [
                                "name",
                                "usage_percent",
                                "used_mib",
                                "total_mib",
                                "temperature_c",
                            ],
                            [int(v) if v.isdigit() else v for v in fields],
                        )
                    )
                )
    info["device"] = (
        "GPU"
        if info["gpus"]
        else ("TPU" if os.getenv("TPU_NAME") or os.getenv("COLAB_TPU_ADDR") else "CPU")
    )
    return info


def read_log(job, offset, limit):
    with (ROOT / job / "output.log").open("rb") as f:
        size = f.seek(0, 2)
        if offset > size:
            offset = 0
        f.seek(offset)
        page = f.read(limit)
        if len(page) == limit and offset + limit < size:
            boundary = max(page.rfind(b"\n"), page.rfind(b"\r"))
            if boundary >= 0:
                page = page[: boundary + 1]
        return {
            "text": page.decode("utf8", "replace"),
            "next_offset": offset + len(page),
            "total_bytes": size,
        }
