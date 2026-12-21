# v2.0.0

- Added pinned client installation, updates, rollback, diagnostics and three-platform CI.
- Added persistent job records on Colab, a FIFO queue, stop and wait controls, incremental logs and FFmpeg progress.
- Added resource metrics, named notebook connections, explicit browser choice and runtime comparison.
- Added resumable checked transfers, downloads, mounted Drive destinations and one-way folder sync.
- Tracked cell results larger than 8192 characters now return JSON text pages. Follow next_offset until null.
- Existing detached processes from earlier versions are not managed. Use their original log paths. Do not resubmit active jobs during migration.
