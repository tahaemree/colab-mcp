# v2.2.0

- Added optional browserless overnight jobs and Drive status via existing Google Colab CLI sessions. The default notebook workflow is unchanged.

# v2.1.0

- Added foreground overnight jobs in saved Drive notebooks, durable state and logs, and status recovery without automatic replay.
- Retry failed browser launches with bounded delays. Never open duplicate tabs while awaiting consent.
- Runtime lifetime and background execution depend on Colab and the account plan.

# v2.0.2

Stability release. Long jobs no longer silently move to a fresh, empty VM.

- Browser messages up to 256 MiB are accepted (was websockets' 1 MiB default). A `get_cells` or cell result carrying a few images passed 1 MiB and closed the connection with code 1009, which then triggered the reconnect below. Set `COLAB_MCP_MAX_MESSAGE_MB` to change it.
- Downloads move 512 KiB per round trip instead of 48 KiB, about ten times faster.
- The scratchpad is never reopened automatically. Reopening its URL creates a new scratch notebook, so Colab assigned a new VM, the uploaded files vanished and the old VM kept using compute units. Saved Drive or GitHub notebooks still reopen.
- Every runtime helper cell checks the VM's boot ID before running. If Colab replaced the VM, the call fails with `RUNTIME_REPLACED` and runs nothing. `colab_status(accept_new_runtime=true)` adopts the new VM.
- `colab_status` reports `last_disconnect` (time, WebSocket close code and reason), `runtime_id` and `runtime_replaced_by`.
- Upload chunks are 512 KiB instead of 2 MiB, because multi-megabyte helper cells stalled the Colab frontend. Set `COLAB_MCP_CHUNK_KB` (64 to 4096) to change this.
- The WebSocket ping timeout is 60 s, so a busy tab is not dropped during a large transfer.

# v2.0.1

Maintenance release. All 31 tool names and parameters are unchanged. The new SDK rejects undeclared arguments.

- Updated FastMCP to 4.2.10, MCP to 2.4.0, websockets to 17.4, Pydantic to 2.14.4 and AnyIO to 4.16.0.
- Preserved the Colab WebSocket handshake and isolated tool metadata across reconnects.
- Kept Python 3.13 support and moved development to Python 3.15.2. Refreshed build, test and CI dependencies.
- Avoided loading the server for CLI maintenance commands and ensured cleanup on startup failure.

# v2.0.0

- Added pinned client installation, updates, rollback, diagnostics and three-platform CI.
- Added persistent job records on Colab, a FIFO queue, stop and wait controls, incremental logs and FFmpeg progress.
- Added resource metrics, named notebook connections, explicit browser choice and runtime comparison.
- Added resumable checked transfers, downloads, mounted Drive destinations and one-way folder sync.
- Tracked cell results larger than 8192 characters now return JSON text pages. Follow next_offset until null.
- Existing detached processes from earlier versions are not managed. Use their original log paths. Do not resubmit active jobs during migration.
