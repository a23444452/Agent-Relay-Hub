import json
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


def test_kimi_relay_overrides_root_config_with_token_env_and_allowlist() -> None:
    config = json.loads((ROOT / ".kimi-code" / "mcp.json").read_text(encoding="utf-8"))

    assert config == {
        "mcpServers": {
            "relay": {
                "url": RELAY_URL,
                "bearerTokenEnvVar": "RELAY_AGENT_TOKEN",
                "enabledTools": ["room_post", "room_fetch"],
            }
        }
    }
    assert "headersHelper" not in config["mcpServers"]["relay"]


def test_grok_relay_uses_scout_token_file_and_disables_vm_status() -> None:
    config = tomllib.loads((ROOT / ".grok" / "config.toml").read_text(encoding="utf-8"))

    assert config == {
        "mcp_servers": {
            "relay": {
                "url": RELAY_URL,
                "bearer_token_file": "~/.config/openab-sb/client-scout.token",
            }
        },
        "disabled_mcp_tools": {"relay": ["vm_status"]},
    }
    assert "permission" not in config
