"""Config management for pinggy-mcp tokens."""

import json
import os
from pathlib import Path
from typing import Any, Optional


def get_config_path() -> Path:
    """Get the config file path, respecting PINGGY_MCP_CONFIG env var."""
    if env_path := os.getenv("PINGGY_MCP_CONFIG"):
        return Path(env_path)

    # Default to ~/.config/pinggy-mcp/config.json on Unix, ~\AppData\Local\pinggy-mcp\config.json on Windows
    if os.name == "nt":  # Windows
        base = Path.home() / "AppData" / "Local" / "pinggy-mcp"
    else:  # Unix
        base = Path.home() / ".config" / "pinggy-mcp"

    return base / "config.json"


def load_config() -> dict[str, Any]:
    """Load config from file. Returns empty config if file doesn't exist."""
    path = get_config_path()
    if not path.exists():
        return {"version": 1, "oauth": {}, "tokens": []}

    try:
        with open(path, "r") as f:
            config = json.load(f)
        # Ensure version, oauth, and tokens keys exist
        config.setdefault("version", 1)
        config.setdefault("oauth", {})
        config.setdefault("tokens", [])
        return config
    except (json.JSONDecodeError, IOError):
        return {"version": 1, "oauth": {}, "tokens": []}


def save_config(config: dict[str, Any]) -> None:
    """Save config to file with restricted permissions."""
    path = get_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    # Write with restricted permissions (not available on Windows)
    with open(path, "w") as f:
        json.dump(config, f, indent=2)

    if os.name != "nt":
        os.chmod(path, 0o600)


def add_token(
    name: str,
    token: str,
    domain: Optional[str] = None,
    port: Optional[int] = None,
    token_type: Optional[str] = None,
) -> str:
    """Add a new token to config. Returns error message if name exists, empty string on success."""
    config = load_config()

    # Check if token name already exists
    if any(t["name"] == name for t in config["tokens"]):
        return f"Token '{name}' already exists. Use update_token to modify."

    config["tokens"].append({
        "name": name,
        "token": token,
        "domain": domain,
        "port": port,
        "type": token_type,
    })
    save_config(config)
    return ""


def remove_token(name: str) -> str:
    """Remove a token from config. Returns error message if not found."""
    config = load_config()
    original_len = len(config["tokens"])
    config["tokens"] = [t for t in config["tokens"] if t["name"] != name]

    if len(config["tokens"]) == original_len:
        return f"Token '{name}' not found."

    save_config(config)
    return ""


def list_tokens() -> list[dict[str, Any]]:
    """List all tokens (without the token secret itself)."""
    config = load_config()
    return [
        {
            "name": t["name"],
            "domain": t.get("domain"),
            "port": t.get("port"),
            "type": t.get("type"),
        }
        for t in config["tokens"]
    ]


def get_token(name: str) -> Optional[str]:
    """Get the token secret by name."""
    config = load_config()
    for token_entry in config["tokens"]:
        if token_entry["name"] == name:
            return token_entry.get("token")
    return None


def find_token_by_port(port: int, token_type: Optional[str] = None) -> Optional[str]:
    """Find and return a token that matches the given port (and optionally type)."""
    config = load_config()
    for token_entry in config["tokens"]:
        if token_entry.get("port") == port:
            if token_type and token_entry.get("type") != token_type:
                continue
            return token_entry.get("token")
    return None


def update_token(
    name: str,
    token: Optional[str] = None,
    domain: Optional[str] = None,
    port: Optional[int] = None,
    token_type: Optional[str] = None,
) -> str:
    """Update an existing token. Returns error message if not found."""
    config = load_config()

    for token_entry in config["tokens"]:
        if token_entry["name"] == name:
            if token is not None:
                token_entry["token"] = token
            if domain is not None:
                token_entry["domain"] = domain
            if port is not None:
                token_entry["port"] = port
            if token_type is not None:
                token_entry["type"] = token_type
            save_config(config)
            return ""

    return f"Token '{name}' not found."


# OAuth session management

def get_oauth_session() -> dict[str, Any]:
    """Load OAuth session from config. Returns empty dict if not found."""
    config = load_config()
    return config.get("oauth", {})


def save_oauth_session(
    access_token: str,
    refresh_token: str,
    expires_at: int,
    user_email: str,
    client_secret: Optional[str] = None,
) -> None:
    """Save OAuth session. File permissions chmod 600 on Unix."""
    config = load_config()
    config["oauth"] = {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "expires_at": expires_at,
        "user_email": user_email,
        "client_secret": client_secret,
    }
    save_config(config)


def clear_oauth_session() -> None:
    """Remove OAuth session from config."""
    config = load_config()
    config.pop("oauth", None)
    save_config(config)
