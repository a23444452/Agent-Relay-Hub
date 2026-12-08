import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELAY_URL = "http://127.0.0.1:8790/mcp/relay"


def test_codex_relay_uses_token_env_and_tool_allowlist() -> None:
    config = tomllib.loads((ROOT / ".codex" / "config.toml").read_text(encoding="utf-8"))

    assert config == {
        "mcp_servers": {
            "relay": {
                "url": RELAY_URL,
                "bearer_token_env_var": "RELAY_AGENT_TOKEN",
                "enabled_tools": ["room_post", "room_fetch"],
            }
        }
    }
    assert "http_headers_helper" not in config["mcp_servers"]["relay"]
