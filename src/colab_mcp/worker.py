"""Standalone supervisor run by the Colab Python interpreter."""

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path


def supervise(folder, cmd, queued):
    folder = Path(folder)
    state = {
        "id": folder.name,
        "path": str(folder / "output.log"),
        "queued": queued,
        "submitted": time.time(),
    }

    def save(status, **fields):
        state.update(status=status, **fields)
        tmp = folder / "state.tmp"
        tmp.write_text(json.dumps(state))
        tmp.replace(folder / "state.json")

    stop = folder / "stop"
    try:
        save("queued", supervisor=os.getpid())
        if queued:
            # Tickets are created in submission order before launching workers.
            while any(
                p.name < folder.name and (p / "ticket").exists()
                for p in folder.parent.iterdir()
            ):
                if stop.exists():
                    break
                time.sleep(0.3)
        if stop.exists():
            save("stopped", finished=time.time())
            return
        with (folder / "output.log").open("ab") as log:
            proc = subprocess.Popen(
                ["/bin/bash", "-c", cmd],
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            save("running", pid=proc.pid, started=time.time())
            stopped = False
            while proc.poll() is None:
                if stop.exists():
                    stopped = True
                    try:
                        os.killpg(proc.pid, signal.SIGTERM)
                    except ProcessLookupError:
                        pass
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        os.killpg(proc.pid, signal.SIGKILL)
                        proc.wait()
                    break
                time.sleep(0.2)
            save(
                "stopped"
                if stopped
                else ("completed" if proc.returncode == 0 else "failed"),
                exit_code=proc.returncode,
                finished=time.time(),
            )
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        save("failed", error=str(exc), finished=time.time())
    finally:
        (folder / "ticket").unlink(missing_ok=True)


if __name__ == "__main__":
    supervise(sys.argv[1], sys.stdin.read(), sys.argv[2] == "1")
