# MCP tool reference / Araç rehberi

Use these JSON arguments with the named MCP tool. Replace placeholders with the returned IDs. Examples are independent, and some modify a notebook or start a process.

Örnekler bağımsızdır. JSON argümanlarını ilgili araca ver. İşler için dönen `id`, hücreler için `get_cells` sonucundaki `id`, uzun işlemler için `run_id` kullanılır. Yıldız zorunlu alanı gösterir.

| Tool | Parameters (* required) | Example arguments |
|---|---|---|
| `select_session` | name*, create | `{"name": "render", "create": true}` |
| `list_sessions` |  | `{}` |
| `close_session` | name* | `{"name": "render"}` |
| `open_colab_browser_connection` | notebook, timeout, url_only, auto_reconnect, browser | `{"browser": "chrome", "timeout": 90}` |
| `colab_status` | probe_runtime, accept_new_runtime | `{"probe_runtime": true}` |
| `run_overnight` | cmd*, job_id*, cli_session | `{"cmd":"echo done > \"$COLAB_JOB_DIR/result.txt\"","job_id":"demo-01"}` |
| `overnight_status` | job_id*, from_drive, cli_session | `{"job_id":"demo-01","from_drive":false}` |
| `run_background` | cmd* | `{"cmd": "sleep 3 && echo done"}` |
| `queue_job` | cmd* | `{"cmd": "ffmpeg -hide_banner -i input.mp4 -progress pipe:1 output.mp4"}` |
| `list_jobs` | offset, limit | `{"limit": 10}` |
| `job_status` | job_id* | `{"job_id": "<id>"}` |
| `stop_job` | job_id* | `{"job_id": "<id>"}` |
| `wait_for_job` | job_id*, timeout | `{"job_id": "<id>"}` |
| `job_logs` | job_id*, offset, limit, issues_only, duration_seconds | `{"job_id": "<id>", "offset": 0, "duration_seconds": 120}` |
| `get_runtime_info` |  | `{}` |
| `get_resource_usage` |  | `{}` |
| `get_gpu_info` |  | `{}` |
| `get_disk_usage` |  | `{}` |
| `tail_log` | path*, lines | `{"path": "/content/test.log", "lines": 10}` |
| `upload_file` | path*, drive | `{"path": "input.mp4"}` |
| `download_file` | path* | `{"path": "/content/output.mp4"}` |
| `list_files` | path, offset, limit | `{"path": "/content"}` |
| `upload_folder` | path*, drive | `{"path": "assets"}` |
| `sync_folder` | path*, replace, drive | `{"path": "assets", "replace": false}` |
| `start_cell_run` | cellId* | `{"cellId": "<id>"}` |
| `cell_run_status` | run_id, offset, limit | `{"run_id": "<run_id>"}` |
| `get_cells` | cellIndexStart, cellIndexEnd, includeOutputs | `{"cellIndexStart": 0, "cellIndexEnd": 2}` |
| `add_code_cell` | cellIndex*, language*, code* | `{"cellIndex": 0, "language": "python", "code": "print(6 * 7)"}` |
| `add_text_cell` | cellIndex*, content* | `{"cellIndex": 0, "content": "# Notes"}` |
| `update_cell` | cellId*, content* | `{"cellId": "<id>", "content": "print(7 * 7)"}` |
| `move_cell` | cellId*, cellIndex* | `{"cellId": "<id>", "cellIndex": 1}` |
| `delete_cell` | cellId* | `{"cellId": "<id>"}` |
| `run_code_cell` | cellId* | `{"cellId": "<id>"}` |

## Overnight execution

### Browserless execution with Google Colab CLI

Install the [official CLI](https://github.com/googlecolab/google-colab-cli) on Linux or macOS. On Windows use WSL Ubuntu-24.04 and prefix CLI commands with `wsl.exe -d Ubuntu-24.04 --exec`. Sign in interactively with `colab sessions`. Choose an existing idle CLI session and run `colab drivemount -s night` once if needed. Replace `night` with your session name. No notebook connection is required. Files in a different VM's /content are unavailable.

- `run_overnight(cmd='echo done > "$COLAB_JOB_DIR/result.txt"', job_id="test-01", cli_session="night")`
- `overnight_status(job_id="test-01", cli_session="night")` reads the Drive report even if the kernel is busy. This takes precedence over from_drive.

Wait for `last_report.status` to show `running` or a final state. On timeout check Drive before doing anything else. Never retry blindly. The CLI can log code locally, so keep secrets out of commands. The [CLI session guide](https://github.com/googlecolab/google-colab-cli/blob/main/docs/01_session_management.md) describes kernel activity. No client heartbeat is required. CLI timeout 0 only disables the local output timeout. Google can reclaim the VM. Write checkpoints to Drive. A stale running report does not prove the job is alive. No session is created, stopped or migrated by these tools.

### Saved notebook

Use only a private, saved Drive notebook with Drive mounted at `/content/drive`. Each job inserts a persistent Python cell containing the full command. Do not include secrets or use a trailing `&`. The command must stay in the foreground. Choose a fresh job ID (1–64 ASCII letters, digits, underscores or hyphens). The job creates `MyDrive/ColabJobs/<job_id>/` exclusively, writes `state.json` and `output.log`, and sets `COLAB_JOB_DIR` for outputs and checkpoints. Existing directories block retries. Do not submit the same ID from multiple machines.

A pending response only means the request was scheduled. Confirm the running report before leaving. Check the last notebook output with `overnight_status` after reconnecting. With a free kernel and mounted Drive, pass `from_drive=true` to read the persisted state instead. A running record can be stale after VM loss. Inspect the actual outputs. No automatic resubmission. The foreground cell occupies the kernel. Interrupt it in Colab to stop. The detached job queue and stop_job do not control this cell.

## Session and output rules

- Start with `default`. Select a named slot before connecting. Selection applies to the whole MCP process. Wait for a switch to finish before new calls. Separate tabs can share a VM.
- Browser choices are `default`, `chrome`, `edge`, `brave` and `firefox`. The status probe compares the current boot ID, device type and first three cell IDs with the previous probe. A null comparison means no baseline. Changes to cell order can also change the comparison.
- `start_cell_run` tracks one outstanding cell per slot. The latest result is held until a new tracked run or a disconnect. Pending includes queue time. Read large JSON results with `cell_run_status` and the returned character offset.
- `run_background` starts immediately. `queue_job` serializes only queued jobs. Reconnect to the same VM and call `list_jobs` to recover IDs. Stop requests apply only to managed process groups. Inspect exit codes even after FFmpeg reports progress=end.
- Log cursors are bytes. Pass `next_offset` to the next `job_logs` call. Use `issues_only=true` for errors and warnings. Use `-progress pipe:1` with FFmpeg and supply the expected output duration for ETA. `wait_for_job` waits at most 60 seconds per call.
- Stage uploads under `~/Downloads/ColabUploads`. Names are relative to this directory. Use a subfolder for folder operations. Set `drive=true` to write to an already mounted `/content/drive/MyDrive/ColabUploads`. No OAuth flow is started.
- Uploads and downloads default to 512 KiB chunks. Repeat an interrupted transfer to resume. Both directions verify SHA-256. Downloads land in `~/Downloads/ColabDownloads`. No local overwrite. Progress notifications depend on client support.
- `sync_folder` is one-way. It skips identical files, reports up to 50 conflict names and never deletes extras. Set `replace=true` only to update conflicting remote files. Large transfers depend on notebook latency. For large renders prefer output directly on mounted Drive.
