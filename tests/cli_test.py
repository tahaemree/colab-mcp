import json
from unittest.mock import patch
import pytest
from colab_mcp.cli import install, REPO


def test_install(tmp_path, monkeypatch):
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    p = tmp_path / ".claude.json"
    p.write_text(
        json.dumps(
            {
                "unrelated": 42,
                "mcpServers": {"colab-mcp": {"command": "uvx", "args": [REPO]}},
            }
        )
    )
    with patch("subprocess.run") as run:
        install("claude", "v2.0.0")
        assert json.loads(p.read_bytes())["unrelated"] == 42
        assert json.loads(p.read_bytes())["mcpServers"]["colab-mcp"]["args"][
            1
        ].endswith("@v2.0.0")
        install("codex", "v2.0.0")
        assert run.call_args.args[0][:3] == ["codex", "mcp", "add"]
        with pytest.raises(SystemExit):
            install("claude", "main")
