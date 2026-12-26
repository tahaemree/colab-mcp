# Colab MCP 2.2.0

[Türkçe rehber](README.tr.md) · [33 tools and examples](TOOLS.md) · [Release notes](CHANGELOG.md)

This independent fork of [Google Colab MCP](https://github.com/googlecolab/colab-mcp) connects a local MCP client to Colab through a browser. The client starts the server over stdio. A local WebSocket bridges each named session to one notebook. All seven standard cell tools are visible before the browser connects.

## Install

Install Git and [uv](https://docs.astral.sh/uv/). Choose **one** command for your client. Restart the client afterwards.

```sh
uvx --from git+https://github.com/tahaemree/colab-mcp.git@v2.2.0 colab-mcp install claude
uvx --from git+https://github.com/tahaemree/colab-mcp.git@v2.2.0 colab-mcp install codex
```

Verify with `claude mcp get colab-mcp` or `codex mcp get colab-mcp`. For **Cursor**, merge this entry into `~/.cursor/mcp.json`. For **Gemini CLI**, merge it into `~/.gemini/settings.json`. Preserve existing settings and avoid duplicate entries.

```json
{
  "mcpServers": {
    "colab-mcp": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/tahaemree/colab-mcp.git@v2.2.0", "colab-mcp"]
    }
  }
}
```

## First notebook

1. Ask the agent to call `open_colab_browser_connection`. Omit `notebook` for a scratchpad or pass a Drive ID or Colab /drive/ or /github/ URL.
2. Approve the local connection in Colab. Keep the tab open. Use `url_only=true` to open the private address yourself. The link contains a token. Never share it.
3. Ask for `colab_status`, then `get_cells`. Use `probe_runtime=true` for a hardware check that may start a runtime. For long jobs open a saved Drive notebook, not the scratchpad: only saved notebooks reconnect to the same VM. The requested path and first few cell IDs are hints. Verify the notebook before modifying it.
4. For long tasks, follow [the job and transfer examples](TOOLS.md). Use private Python notebooks. Temporary helper cells are removed after execution, but their contents may remain in history. Avoid secrets. A runtime reset can erase files and jobs.

## Overnight jobs

For browserless jobs, pass an existing Google CLI session as `cli_session` to both overnight tools. See [CLI setup](TOOLS.md#browserless-execution-with-google-colab-cli).

Connect to a saved private Drive notebook and mount Drive. Run `run_overnight` with a unique job ID. It runs real work in a persistent foreground cell without relying on a local polling loop. Use `$COLAB_JOB_DIR` for results. Wait for the running report and verify your plan supports background execution before closing your computer. The [Colab FAQ](https://research.google.com/colaboratory/faq.html) describes compute limits. A disconnect or runtime reset can still stop work. See [recovery and examples](TOOLS.md#overnight-execution).

## Maintenance

```sh
uvx --from git+https://github.com/tahaemree/colab-mcp.git@v2.2.0 colab-mcp doctor
uvx --from git+https://github.com/tahaemree/colab-mcp.git@v2.2.0 colab-mcp update claude --ref v2.2.0
uvx --from git+https://github.com/tahaemree/colab-mcp.git@v2.2.0 colab-mcp rollback claude --ref v2.0.0
```

Replace `claude` with `codex` for Codex. Update and rollback accept a release tag or 40-character commit ID. Claude upgrades save the previous arguments in `~/.claude-colab-previous.json`. The doctor checks Git, uvx, client paths and local listening. If local checks pass but connection times out, confirm the dialog in the right browser, check local network permissions and retry after checking status. No job is replayed on reconnect.

## Development

```sh
uv sync --locked
uv run pytest -q
uv run ruff check src tests
uv run colab-mcp doctor
uv run colab-mcp
```

The last command waits for MCP input on stdin. In a local client set command to `uv` and arguments to `["--directory", "/absolute/path/to/colab-mcp", "run", "colab-mcp"]`. CI runs on Linux, Windows and macOS. The supervisor test needs Linux.
