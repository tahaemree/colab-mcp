"""Install a pinned release or diagnose local prerequisites."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path

from .websocket_server import ColabWebSocketServer

REPO = "git+https://github.com/tahaemree/colab-mcp.git"


async def doctor():
    checks = {key: shutil.which(key) for key in ("git", "uvx", "claude", "codex")}
    try:
        async with ColabWebSocketServer() as server:
            checks["loopback"] = bool(server.port)
    except OSError as exc:
        checks["loopback"] = False
        checks["error"] = str(exc)
    print(
        json.dumps(
            dict(version=version("colab-mcp"), python=sys.version.split()[0], **checks),
            indent=2,
        )
    )
    if not all(checks[k] for k in ("git", "uvx", "loopback")):
        raise SystemExit(1)


def install(client, ref):
    if not re.fullmatch(r"v\d+\.\d+\.\d+|[0-9a-f]{40}", ref):
        raise SystemExit("Use a release tag or full commit SHA.")
    args = ["--from", f"{REPO}@{ref}", "colab-mcp"]
    subprocess.run(["uvx", *args, "--help"], check=True, stdout=subprocess.DEVNULL)
    if client == "codex":
        subprocess.run(
            [
                shutil.which("codex") or "codex",
                "mcp",
                "add",
                "colab-mcp",
                "--",
                "uvx",
                *args,
            ],
            check=True,
        )
        return
    path = Path.home() / ".claude.json"
    raw = path.read_bytes() if path.exists() else b"{}"
    cfg = json.loads(raw)
    entry = cfg.get("mcpServers", {}).get("colab-mcp")
    if entry is None:
        subprocess.run(
            [
                shutil.which("claude") or "claude",
                "mcp",
                "add",
                "-s",
                "user",
                "colab-mcp",
                "--",
                "uvx",
                *args,
            ],
            check=True,
        )
        return
    if entry.get("command") != "uvx" or not any(
        "github.com/tahaemree/colab-mcp" in x or "github.com/googlecolab/colab-mcp" in x
        for x in entry.get("args", [])
    ):
        raise SystemExit(
            "Unrecognized colab-mcp entry. Check your client configuration."
        )
    if entry["args"] == args:
        return
    backup = path.with_name(".claude-colab-previous.json")
    backup.write_text(json.dumps(entry["args"]), encoding="utf8")
    previous = entry["args"]
    entry["args"] = args
    updated = json.dumps(cfg, ensure_ascii=False, indent=2).encode()
    if len(previous) == 3 and previous[0] == "--from" and previous[2] == "colab-mcp":
        patched = raw.replace(
            json.dumps(previous[1]).encode(), json.dumps(args[1]).encode(), 1
        )
        if json.loads(patched) == cfg:
            updated = patched
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(updated)
    try:
        if path.read_bytes() != raw:
            raise SystemExit("Configuration changed during install. Retry.")
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
