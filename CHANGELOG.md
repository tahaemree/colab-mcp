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
