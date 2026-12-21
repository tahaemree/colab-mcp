# Colab MCP

[Türkçe kurulum](README.tr.md)

This independent fork of [Google Colab MCP](https://github.com/googlecolab/colab-mcp)
connects a local MCP client to Colab in your browser. It creates a fresh MCP session
for each browser connection, supports retries after a timeout and skips unused
Jupyter and OAuth dependencies.

## Quick start

Install Git and [uv](https://docs.astral.sh/uv/). The seven standard cell tools are advertised at startup, including for clients that cache the initial tool list.
Replace the existing Colab entry if you already have one.

```json
{
  "mcpServers": {
    "colab-mcp": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/tahaemree/colab-mcp.git", "colab-mcp"],
      "timeout": 90000
    }
  }
}
```

1. Restart your client and ask it to call `open_colab_browser_connection`.
2. Sign in and approve the connection in Colab. Keep the tab open.
3. Ask the agent to list the notebook tools before editing a cell.

Call `colab_status` to check the browser connection without opening a tab.
If setup takes longer than 60 seconds, check the status and retry the connection
if it returns false. A connected browser does not guarantee a running kernel.
After an interrupted execution, check the notebook output before repeating it.

## Existing notebooks and long runs

Pass a Drive file ID or a Colab URL (`/drive/...` or `/github/.../blob/...ipynb`)
as `notebook` to `open_colab_browser_connection`. Omit it for a scratchpad.
Close the connected tab before switching notebooks.

Use `get_cells` to find the cell ID, then `start_cell_run(cellId="...")`.
Poll `cell_run_status(run_id="...")` for elapsed seconds, status and output.
Only the latest tracked run in this connection is retained. Pending includes
queue time. If disconnected, inspect outputs before retrying. Losing tracking
does not stop code in Colab.

## Development

```sh
uv sync --locked
uv run pytest -q
uv run ruff check src tests
```

### Local Gemini CLI setup

```
...
  "mcpServers": {
    "colab-mcp": {
      "command": "uv",
      "args": ["run", "colab-mcp"],
      "cwd": "/path/to/github/colab-mcp",
      "timeout": 90000
    }
  }
...
```

## Connection and runtime tools

- `open_colab_browser_connection` accepts `timeout` in seconds (0–600), `notebook`, `url_only` and `auto_reconnect`. Read `result` and `reason`. In URL-only mode open the private link in your preferred browser. Never share this token-bearing URL.
- On disconnect, the default mode waits five seconds and tries reopening the same URL once. Colab may ask for confirmation. No code is replayed. Set `auto_reconnect=false` while connected before intentionally closing the tab. Manual links never reopen automatically.
- `colab_status` reports the requested path, not a verified tab ID. Set `probe_runtime=true` to run a Python hardware check that may start a runtime.
- `run_background(cmd)` launches a detached Bash process on Colab and returns a PID and log path. Use `tail_log(path, lines=40)` to read up to 500 lines from the final 32 KiB. Jobs depend on the lifetime of the runtime.
- `upload_file(path)` accepts a filename under `~/Downloads/ColabUploads`. It transfers 2 MiB chunks, verifies SHA-256 and publishes to `/content` without overwriting. Increase your client timeout for large transfers. Interrupted transfers may leave partial files.

Use a private Python notebook. Runtime helpers insert and remove temporary code cells. Commands, outputs and uploaded data may persist in notebook history.
