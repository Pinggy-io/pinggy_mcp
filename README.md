# pinggy-mcp

An MCP (Model Context Protocol) server for [Pinggy](https://pinggy.io). Lets AI assistants like **Claude Desktop**, **Claude Code**, and **Cursor** create and manage public tunnels to your local services — just by asking in natural language.

> _"Expose my dev server on port 3000 to the internet"_ → Claude calls Pinggy and gives you back a public URL.

> ⚠️ **Status: Experimental.** Sharing privately for early feedback — expect rough edges. Please report bugs.

---

## What it does

- **Public tunnels in one sentence.** Ask Claude to expose any local port and get back a public URL.
- **All Pinggy features.** HTTP, TCP, TLS, and UDP tunnels; IP whitelisting; header rewriting; web debugger; custom domains.
- **Anonymous by default.** No account needed to try it out.
- **OAuth2 login.** Authenticate with your Pinggy account via browser — no copy-pasting tokens.
- **Tokens when you need them.** Save Pinggy tokens (with optional domain/port) and the server picks the right one automatically.
- **Directory sharing.** Expose a local folder over WebDAV with a public Pinggy URL in one command.

---

## Prerequisites

- **Python 3.10 or newer**
- **[uv](https://docs.astral.sh/uv/)** (recommended) — install with:
  ```bash
  curl -LsSf https://astral.sh/uv/install.sh | sh
  ```
  (Alternative: `pipx`)

---

## Quick Start

You won't install anything explicitly — your MCP client will run `uvx`, which fetches and runs `pinggy-mcp` on demand.

### Claude Desktop

Edit your Claude Desktop config:

- **macOS:** `~/Library/Application Support/Claude/claude_desktop_config.json`
- **Windows:** `%APPDATA%\Claude\claude_desktop_config.json`
- **Linux:** `~/.config/Claude/claude_desktop_config.json`

```json
{
  "mcpServers": {
    "pinggy-mcp": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/abhimp/pinggy_mcp.git",
        "pinggy-mcp"
      ]
    }
  }
}
```

Restart Claude Desktop. You should see `pinggy` in the MCP indicator at the bottom of the input box.

### Claude Code

```bash
claude mcp add pinggy-mcp -- uvx --from git+https://github.com/abhimp/pinggy_mcp.git pinggy-mcp
```

Verify:
```bash
claude mcp list
```

### VS Code

Open your VS Code MCP config file:

- **macOS / Linux:** `~/.vscode/mcp.json`
- **Windows:** `%APPDATA%\Code\User\mcp.json`

Or add a workspace-scoped config at `.vscode/mcp.json` in your project root.

```json
{
  "servers": {
    "pinggy-mcp": {
      "type": "stdio",
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/abhimp/pinggy_mcp.git",
        "pinggy-mcp"
      ]
    }
  }
}
```

Reload VS Code (**Developer: Reload Window** from the command palette) for the change to take effect.

### Cursor

Edit `~/.cursor/mcp.json` for a global config, or `.cursor/mcp.json` in your project root for a per-project config:

```json
{
  "mcpServers": {
    "pinggy-mcp": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/abhimp/pinggy_mcp.git",
        "pinggy-mcp"
      ]
    }
  }
}
```

### Windsurf

Edit `~/.codeium/windsurf/mcp_config.json`:

```json
{
  "mcpServers": {
    "pinggy-mcp": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/abhimp/pinggy_mcp.git",
        "pinggy-mcp"
      ]
    }
  }
}
```

Restart Windsurf after saving.

---

## Try it

Once installed, just chat with Claude. Some things to try:

**Authentication:**
- _"Log in to Pinggy."_
- _"Am I logged in to Pinggy?"_
- _"Show my Pinggy profile."_

**Tunnels:**
- _"Start a public tunnel to my web server on port 3000."_
- _"Open an SSH tunnel to localhost:22."_
- _"Show me the URL of my running tunnel."_
- _"List all my active tunnels."_
- _"Stop the tunnel."_
- _"Enable the web debugger so I can inspect requests."_
- _"Only let traffic from 1.2.3.4 hit my tunnel."_

**File sharing:**
- _"Share my ~/Downloads folder over the internet."_
- _"Stop sharing the directory."_
- _"What directories am I currently sharing?"_

**Token management:**
- _"Save my Pinggy token `pgABC123` as 'my-app' for port 8080."_
- _"Start a tunnel to port 8080."_ → it'll automatically use the saved token.

---

## Authentication

Pinggy uses the **OAuth 2.0 Device Authorization Grant** flow (RFC 8628). You authenticate once in your browser and the MCP server stores and automatically refreshes your session — no tokens to copy-paste, no secrets to configure.

### How it works

1. Ask Claude to log in: _"Log in to Pinggy"_
2. Claude calls `authenticate`, which contacts the Pinggy backend and gets back a URL
3. Open the URL in your browser and log in to your Pinggy account
4. The MCP server polls in the background until you approve — then stores your session automatically

No environment variables or manual configuration required.

### Checking your session

> _"Am I logged in to Pinggy?"_

### Viewing your profile

> _"Show my Pinggy profile"_

### Logging out

> _"Log out of Pinggy"_

### Session persistence

Your session is saved to the config file and restored automatically each time the MCP server starts. The access token is refreshed silently before it expires — you only need to log in once.

| OS | Config file |
|----|-------------|
| Linux / macOS | `~/.config/pinggy-mcp/config.json` |
| Windows | `%LOCALAPPDATA%\pinggy-mcp\config.json` |
| Custom | Set `PINGGY_MCP_CONFIG` env var |

The file is `chmod 600` on Unix (only you can read it).

---

## Token Configuration

OAuth handles authentication automatically. **Saved tokens are only needed** if you want to use a specific Pinggy token for a particular port or domain (e.g. for persistent subdomains or custom domains on a per-app basis).

### Saving a token manually

> _"Save my Pinggy token `pgABC123` as 'my-app' for port 8080."_

### Token file format

```json
{
  "version": 1,
  "tokens": [
    {
      "name": "my-app",
      "token": "pgXXXXXXXXXXXXXXXXX",
      "domain": "myapp.pinggy.link",
      "port": 8080,
      "type": "http"
    }
  ]
}
```

### How a token is chosen for each tunnel

1. If you name a token explicitly (`token_name`), that one is used.
2. Else if you pass a raw token string, that is used.
3. Else if a saved token's `port` matches your local port, it's auto-selected.
4. Else if you're logged in via OAuth, your account token is used.
5. Else the tunnel runs anonymously.

---

## Available Tools

### Authentication
| Tool | Purpose |
|------|---------|
| `authenticate` | Start OAuth2 device flow — returns a URL to open in your browser |
| `check_authentication` | Show login status, email, and token expiry |
| `get_profile` | Fetch your Pinggy account profile |
| `logout` | Clear stored OAuth session |

### Tunnels
| Tool | Purpose |
|------|---------|
| `start_tunnel` | Start a tunnel (HTTP/TCP/TLS/UDP) with optional IP allow-list, header rewriting, web debugger |
| `stop_tunnel` | Stop a running tunnel by ID |
| `list_tunnels` | Show all tunnels (active + stopped) |
| `get_tunnel_info` | URLs and status for one tunnel |

### File sharing
| Tool | Purpose |
|------|---------|
| `share_directory` | Expose a local directory over WebDAV via a public Pinggy URL |
| `stop_file_share` | Stop a file share (stops WebDAV server and tunnel) |
| `list_file_shares` | List all active file shares |

### Token management
| Tool | Purpose |
|------|---------|
| `add_token` | Save a Pinggy token (optionally with domain/port/type) |
| `remove_token` | Delete a saved token |
| `list_tokens` | List saved tokens (secrets masked) |
| `update_token` | Modify a saved token |

You don't normally call these directly — Claude picks them based on what you ask.

---

## How tunnels work

- **Tunnels live inside the MCP server process.** When your AI client (Claude Desktop / Code / Cursor) restarts, the MCP server restarts too, and **all running tunnels die.** Restart them when you come back.
- **URLs are immediate.** As soon as `start_tunnel` returns, the public URL is live and you can share it.
- **Multiple tunnels are fine.** You can have several running at once, each with its own ID.

---

## Troubleshooting

**`uvx: command not found`** — install [uv](https://docs.astral.sh/uv/) first (see Prerequisites).

**Tool calls return "Token 'X' not found"** — the name doesn't exist in your config. Run `list_tokens` to see what's saved.

**Tunnel starts but `forward_to` URL is unreachable** — your local service isn't actually running on that port. Test locally first: `curl localhost:8080`.

**Permission denied reading config** — the config file is `chmod 600`. Make sure you're running as the same user that created it.

**Authentication fails for private repo install** — for SSH, run `ssh -T git@github.com` to verify your key works. For HTTPS, run `gh auth login`.

**Need to update to the latest version** — clear the uvx cache: `uv cache clean pinggy-mcp`.

---

## Local development

```bash
git clone git@github.com:abhimp/pinggy_mcp.git
cd pinggy_mcp

# Install in a venv
python3 -m venv .venv
source .venv/bin/activate
pip install -e .

# Run it (it speaks MCP over stdio — usually launched by your AI client)
pinggy-mcp
```

Point your MCP client at the local install instead of `uvx`:

```json
{
  "mcpServers": {
    "pinggy": {
      "command": "/absolute/path/to/.venv/bin/pinggy-mcp"
    }
  }
}
```

---

## Feedback

This is being shared with a small group for early testing. Please file issues, however small, at:

👉 https://github.com/abhimp/pinggy_mcp/issues

Things especially useful to hear about:
- What worked, what didn't
- Tools that felt missing or oddly named
- Ergonomics of the natural-language interaction
- Crashes / weird errors

---

## License

Apache License 2.0
