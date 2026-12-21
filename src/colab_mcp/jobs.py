import inspect
import re

from fastmcp.exceptions import ToolError

from . import logs, remote, worker


class Jobs:
    def __init__(self, runtime):
        self.runtime = runtime

    async def query(self, fn, *args):
        code = inspect.getsource(remote) + f"\nprint(json.dumps({fn}(*{args!r})))"
        return await self.runtime.execute(self.runtime.client(), code)

    @staticmethod
    def validate(job_id):
        if not re.fullmatch(r"[0-9]+-[0-9a-f]{32}", job_id):
            raise ToolError("Use the id returned by run_background or queue_job.")

    async def run_background(self, cmd: str) -> dict:
        """Start a detached Bash job on Colab. Returns id and log path. Runtime deletion ends jobs."""
        return await self.query("launch", cmd, False, inspect.getsource(worker))

    async def queue_job(self, cmd: str) -> dict:
        """Queue a Bash job behind previously queued jobs on this runtime."""
        return await self.query("launch", cmd, True, inspect.getsource(worker))

    async def list_jobs(self, offset: int = 0, limit: int = 20) -> dict:
        """List managed jobs on this Colab runtime, newest first."""
        if offset < 0 or not 1 <= limit <= 100:
            raise ToolError("Use a nonnegative offset and limit 1–100.")
        return await self.query("jobs", offset, limit)

    async def job_status(self, job_id: str) -> dict:
        """Read a managed job's status, elapsed seconds and exit code."""
        self.validate(job_id)
        return await self.query("status", job_id)

    async def stop_job(self, job_id: str) -> dict:
        """Request cancellation of a managed job and its process group. Check status afterwards."""
        self.validate(job_id)
        return await self.query("status", job_id, 0, True)

    async def wait_for_job(self, job_id: str, timeout: int = 20) -> dict:
        """Wait up to 60 seconds for a job and return its current state."""
        self.validate(job_id)
        if not 0 <= timeout <= 60:
            raise ToolError("Timeout must be between 0 and 60.")
        return await self.query("status", job_id, timeout)

    async def job_logs(
        self,
        job_id: str,
        offset: int = 0,
        limit: int = 8192,
        issues_only: bool = False,
        duration_seconds: float | None = None,
    ) -> dict:
        """Read new log bytes using next_offset. Collapse repeats and parse FFmpeg. Supply duration for ETA across pages."""
        self.validate(job_id)
        if (
            offset < 0
            or not 1 <= limit <= 32768
            or (duration_seconds is not None and duration_seconds <= 0)
        ):
            raise ToolError(
                "Use nonnegative offset, 1-32768 bytes and positive duration."
            )
        data = await self.query("read_log", job_id, offset, limit)
        text = data["text"]
        data["ffmpeg"] = logs.summary(text, duration_seconds)
        data["text"] = logs.compact(text, issues_only)
        return data

    async def get_runtime_info(self) -> dict:
        """Query Colab device, boot ID, uptime, Python, GPUs, CPU, memory and disk."""
        return await self.query("metrics")

    async def get_resource_usage(self) -> dict:
        """Read CPU utilization, memory and disk in bytes, GPU metrics in MiB."""
        info = await self.get_runtime_info()
        return {k: info[k] for k in ("cpu_percent", "ram", "disk", "gpus")}

    async def get_disk_usage(self) -> dict:
        """Get /content disk capacity, usage and free space in bytes."""
        return (await self.get_runtime_info())["disk"]

    async def get_gpu_info(self) -> dict:
        """Get GPU model, utilization, VRAM and temperature on Colab."""
        info = await self.get_runtime_info()
        return {"device": info["device"], "gpus": info["gpus"]}

    def tools(self):
        return [
            self.run_background,
            self.queue_job,
            self.list_jobs,
            self.job_status,
            self.stop_job,
            self.wait_for_job,
            self.job_logs,
            self.get_runtime_info,
            self.get_resource_usage,
            self.get_gpu_info,
            self.get_disk_usage,
        ]
