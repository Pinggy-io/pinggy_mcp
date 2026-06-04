"""MCP server for Pinggy."""

import asyncio
import json

from mcp.server.lowlevel import Server
from mcp.types import TextContent, Tool

from .auth import OAuthManager
from .config import (
    add_token,
    find_token_by_port,
    get_token,
    list_tokens,
    remove_token,
    update_token,
)
from .davfs import WebDAVManager
from .tunnels import TunnelManager

# Global managers
oauth_manager = OAuthManager()
tunnel_manager = TunnelManager()
webdav_manager = WebDAVManager()


# Define tools
TOOLS = [
    Tool(
        name="authenticate",
        description="Authenticate with Pinggy using OAuth device code flow. Opens a browser for user to log in.",
        inputSchema={
            "type": "object",
            "properties": {},
        },
    ),
    Tool(
        name="check_authentication",
        description="Check if user is authenticated and see authentication status",
        inputSchema={
            "type": "object",
            "properties": {},
        },
    ),
    Tool(
        name="logout",
        description="Log out and clear stored Pinggy credentials",
        inputSchema={
            "type": "object",
            "properties": {},
        },
    ),
    Tool(
        name="get_profile",
        description="Get the authenticated user's profile information",
        inputSchema={
            "type": "object",
            "properties": {},
        },
    ),
    Tool(
        name="share_directory",
        description="Share a directory via Pinggy using WebDAV file sharing (spawns WebDAV server + tunnel)",
        inputSchema={
            "type": "object",
            "properties": {
                "directory": {
                    "type": "string",
                    "description": "Directory path to share (e.g., ~/Documents or /tmp/files)",
                },
                "port": {
                    "type": "integer",
                    "description": "Port for WebDAV server (optional, default 8765, use 0 for auto-select)",
                },
                "create_tunnel": {
                    "type": "boolean",
                    "description": "Create a Pinggy tunnel for the share (default: true)",
                },
                "username": {
                    "type": "string",
                    "description": "Basic auth username (optional, no auth if not provided)",
                },
                "password": {
                    "type": "string",
                    "description": "Basic auth password (required if username is provided)",
                },
                "token_name": {
                    "type": "string",
                    "description": "Saved token name for tunnel (optional, uses OAuth if available)",
                },
                "token": {
                    "type": "string",
                    "description": "Raw Pinggy token for tunnel (optional)",
                },
            },
            "required": ["directory"],
        },
    ),
    Tool(
        name="stop_file_share",
        description="Stop sharing a directory (stops WebDAV server and Pinggy tunnel)",
        inputSchema={
            "type": "object",
            "properties": {
                "share_id": {
                    "type": "string",
                    "description": "ID of the file share to stop",
                },
            },
            "required": ["share_id"],
        },
    ),
    Tool(
        name="list_file_shares",
        description="List all currently shared directories",
        inputSchema={
            "type": "object",
            "properties": {},
        },
    ),
    Tool(
        name="start_tunnel",
        description="Start a tunnel to expose a local service publicly via Pinggy",
        inputSchema={
            "type": "object",
            "properties": {
                "forward_to": {
                    "type": "string",
                    "description": "Local address to forward (e.g., 'localhost:8080' or just '8080')",
                },
                "type": {
                    "type": "string",
                    "enum": ["http", "tcp", "tls", "udp"],
                    "description": "Tunnel type (default: http)",
                },
                "token_name": {
                    "type": "string",
                    "description": "Name of a saved token to use",
                },
                "token": {
                    "type": "string",
                    "description": "Raw Pinggy token (if not using token_name)",
                },
                "ip_whitelist": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of allowed IPs/CIDR blocks",
                },
                "header_modification": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "type": {"type": "string", "enum": ["add", "remove", "update"]},
                            "key": {"type": "string"},
                            "value": {"type": "array", "items": {"type": "string"}},
                        },
                    },
                    "description": "Header modification rules (list of {type: 'add'|'remove'|'update', key: string, value?: string[]})",
                },
                "local_server_tls": {
                    "type": "boolean",
                    "description": "Whether the local server uses TLS",
                },
                "reverse_proxy": {
                    "type": "boolean",
                    "description": "Enable reverse proxy (rewrite Host/SNI headers, default: true)",
                },
                "web_debugger_port": {
                    "type": "integer",
                    "description": "Port for web debugging interface (optional)",
                },
                "force": {
                    "type": "boolean",
                    "description": "Force tunnel creation",
                },
            },
            "required": ["forward_to"],
        },
    ),
    Tool(
        name="stop_tunnel",
        description="Stop a running tunnel",
        inputSchema={
            "type": "object",
            "properties": {
                "tunnel_id": {
                    "type": "string",
                    "description": "ID of the tunnel to stop",
                },
            },
            "required": ["tunnel_id"],
        },
    ),
    Tool(
        name="list_tunnels",
        description="List all tunnels (active and stopped)",
        inputSchema={
            "type": "object",
            "properties": {},
        },
    ),
    Tool(
        name="get_tunnel_info",
        description="Get detailed information about a specific tunnel",
        inputSchema={
            "type": "object",
            "properties": {
                "tunnel_id": {
                    "type": "string",
                    "description": "ID of the tunnel",
                },
            },
            "required": ["tunnel_id"],
        },
    ),
    Tool(
        name="add_token",
        description="Add a new Pinggy authentication token to config",
        inputSchema={
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Unique name for this token",
                },
                "token": {
                    "type": "string",
                    "description": "The Pinggy authentication token",
                },
                "domain": {
                    "type": "string",
                    "description": "Associated custom domain (optional)",
                },
                "port": {
                    "type": "integer",
                    "description": "Associated local port for auto-detection (optional)",
                },
                "type": {
                    "type": "string",
                    "enum": ["http", "tcp", "tls", "udp"],
                    "description": "Associated tunnel type (optional)",
                },
            },
            "required": ["name", "token"],
        },
    ),
    Tool(
        name="remove_token",
        description="Remove a saved Pinggy authentication token",
        inputSchema={
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Name of the token to remove",
                },
            },
            "required": ["name"],
        },
    ),
    Tool(
        name="list_tokens",
        description="List all saved Pinggy tokens (token secrets are masked)",
        inputSchema={
            "type": "object",
            "properties": {},
        },
    ),
    Tool(
        name="update_token",
        description="Update a saved Pinggy token",
        inputSchema={
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Name of the token to update",
                },
                "token": {
                    "type": "string",
                    "description": "New token value (optional)",
                },
                "domain": {
                    "type": "string",
                    "description": "New domain (optional)",
                },
                "port": {
                    "type": "integer",
                    "description": "New port (optional)",
                },
                "type": {
                    "type": "string",
                    "enum": ["http", "tcp", "tls", "udp"],
                    "description": "New tunnel type (optional)",
                },
            },
            "required": ["name"],
        },
    ),
]


async def handle_tool_call(name: str, arguments: dict) -> str:
    """Route tool calls to handlers."""
    if name == "authenticate":
        return await handle_authenticate(arguments)
    elif name == "check_authentication":
        return handle_check_authentication(arguments)
    elif name == "logout":
        return handle_logout(arguments)
    elif name == "get_profile":
        return await handle_get_profile(arguments)
    elif name == "share_directory":
        return await handle_share_directory(arguments)
    elif name == "stop_file_share":
        return handle_stop_file_share(arguments)
    elif name == "list_file_shares":
        return handle_list_file_shares(arguments)
    elif name == "start_tunnel":
        return await handle_start_tunnel(arguments)
    elif name == "stop_tunnel":
        return handle_stop_tunnel(arguments)
    elif name == "list_tunnels":
        return handle_list_tunnels(arguments)
    elif name == "get_tunnel_info":
        return handle_get_tunnel_info(arguments)
    elif name == "add_token":
        return handle_add_token(arguments)
    elif name == "remove_token":
        return handle_remove_token(arguments)
    elif name == "list_tokens":
        return handle_list_tokens(arguments)
    elif name == "update_token":
        return handle_update_token(arguments)
    else:
        return json.dumps({"error": f"Unknown tool: {name}"})


# OAuth handlers

async def handle_authenticate(args: dict) -> str:
    """Start OAuth device code flow."""
    result = await oauth_manager.start_device_auth()

    if "error" in result:
        return json.dumps(result)

    return json.dumps(
        {
            "status": "authenticating",
            "verification_uri_complete": result.get("verification_uri_complete"),
            "user_code": result.get("user_code"),
            "expires_in": result.get("expires_in"),
            "message": "Open the URL above in your browser and log in. This window will check for completion automatically.",
        }
    )


def handle_check_authentication(args: dict) -> str:
    """Check authentication status."""
    authenticated = oauth_manager.is_authenticated()
    polling = oauth_manager.is_polling()

    result = {
        "authenticated": authenticated,
        "in_progress": polling,
    }

    if authenticated:
        result["email"] = oauth_manager.user_email or "unknown"
        result["expires_at"] = oauth_manager.expires_at

    if polling and oauth_manager.last_error:
        result["polling_error"] = oauth_manager.last_error

    return json.dumps(result)


def handle_logout(args: dict) -> str:
    """Logout and clear credentials."""
    oauth_manager.logout()
    return json.dumps({"status": "logged_out"})


async def handle_get_profile(args: dict) -> str:
    """Get authenticated user profile."""
    if not oauth_manager.is_authenticated():
        return json.dumps({"error": "Not authenticated. Run 'authenticate' first."})

    try:
        profile = await oauth_manager.get_profile()
        return json.dumps({"profile": profile})
    except RuntimeError as e:
        return json.dumps({"error": str(e)})


# File sharing handlers

async def handle_share_directory(args: dict) -> str:
    """Share a directory via WebDAV + optionally Pinggy tunnel."""
    directory = args.get("directory")
    if not directory:
        return json.dumps({"error": "directory is required"})

    port = args.get("port", 8765)
    create_tunnel = args.get("create_tunnel", True)
    username = args.get("username")
    password = args.get("password")

    # Validate username/password
    if (username and not password) or (password and not username):
        return json.dumps(
            {"error": "Both username and password are required for basic auth"}
        )

    # Start WebDAV server
    server_id, error = webdav_manager.start_server(
        directory=directory,
        port=port,
        username=username,
        password=password,
    )

    if error:
        return json.dumps({"error": error, "share_id": server_id})

    server = webdav_manager.get_server(server_id)
    response = {
        "status": "started",
        "share_id": server_id,
        "directory": server.directory,
        "port": server.port,
        "local_url": f"dav://127.0.0.1:{server.port}",
    }

    # Optionally create tunnel
    if create_tunnel:
        # Resolve token
        token = None
        if token_name := args.get("token_name"):
            token = get_token(token_name)
            if not token:
                webdav_manager.stop_server(server_id)
                return json.dumps({"error": f"Token '{token_name}' not found"})
        elif explicit_token := args.get("token"):
            token = explicit_token
        else:
            # Try OAuth if authenticated
            if oauth_manager.is_authenticated():
                try:
                    await oauth_manager.refresh_if_needed()
                except RuntimeError:
                    oauth_manager.logout()
                token = oauth_manager.get_current_token()

        tunnel_id, tunnel_error = tunnel_manager.start_tunnel(
            forward_to=f"localhost:{server.port}",
            tunnel_type="http",
            token=token,
        )

        if not tunnel_error:
            tunnel_info = tunnel_manager.get_tunnel_info(tunnel_id)
            webdav_manager.set_tunnel_info(
                server_id, tunnel_id, tunnel_info.get("urls", [])
            )
            response["share_id"] = server_id
            response["public_urls"] = tunnel_info.get("urls", [])
            urls_str = ", ".join(tunnel_info.get("urls", []))
            response["message"] = f"Directory shared! Access at: {urls_str}"
        else:
            response["tunnel_error"] = tunnel_error
            response["message"] = f"Directory shared locally on port {server.port}, but tunnel failed. Local access: dav://127.0.0.1:{server.port}"
    else:
        response["message"] = f"Directory shared locally on port {server.port}. Local access: dav://127.0.0.1:{server.port}"

    if username:
        response["auth"] = "basic"

    return json.dumps(response)


def handle_stop_file_share(args: dict) -> str:
    """Stop sharing a directory."""
    share_id = args.get("share_id")
    if not share_id:
        return json.dumps({"error": "share_id is required"})

    server = webdav_manager.get_server(share_id)
    if not server:
        return json.dumps({"error": f"File share '{share_id}' not found"})

    # Stop tunnel if it exists
    if server.tunnel_id:
        tunnel_manager.stop_tunnel(server.tunnel_id)

    # Stop WebDAV server
    error = webdav_manager.stop_server(share_id)
    if error:
        return json.dumps({"error": error})

    return json.dumps({"status": "stopped", "share_id": share_id})


def handle_list_file_shares(args: dict) -> str:
    """List all file shares."""
    servers = webdav_manager.list_servers()
    # Rename server_id to share_id in response for consistency
    for server in servers:
        server["share_id"] = server.pop("server_id")
    return json.dumps({"shares": servers})


# Tunnel handlers

async def handle_start_tunnel(args: dict) -> str:
    """Start a tunnel with token resolution and refresh."""
    forward_to = args.get("forward_to")
    if not forward_to:
        return json.dumps({"error": "forward_to is required"})

    tunnel_type = args.get("type", "http")

    # Resolve token with OAuth fallback
    token = None
    if token_name := args.get("token_name"):
        token = get_token(token_name)
        if not token:
            return json.dumps({"error": f"Token '{token_name}' not found"})
    elif explicit_token := args.get("token"):
        token = explicit_token
    else:
        # Try to auto-match by port
        if isinstance(forward_to, str) and ":" in forward_to:
            try:
                port = int(forward_to.split(":")[-1])
                token = find_token_by_port(port, tunnel_type)
            except (ValueError, IndexError):
                pass

    # Fall back to OAuth if no explicit token found
    if not token and oauth_manager.is_authenticated():
        # Refresh token if needed
        try:
            await oauth_manager.refresh_if_needed()
        except RuntimeError:
            # Refresh failed, token is invalid
            oauth_manager.logout()
            return json.dumps(
                {
                    "error": "OAuth token expired and couldn't refresh. Please run 'authenticate' again."
                }
            )

        token = oauth_manager.get_current_token()

    # Extract other args
    ip_whitelist = args.get("ip_whitelist")
    header_modification = args.get("header_modification")
    local_server_tls = args.get("local_server_tls", False)
    reverse_proxy = args.get("reverse_proxy", True)
    web_debugger_port = args.get("web_debugger_port")
    force = args.get("force", False)

    tunnel_id, error = tunnel_manager.start_tunnel(
        forward_to=forward_to,
        tunnel_type=tunnel_type,
        token=token,
        ip_whitelist=ip_whitelist,
        header_modification=header_modification,
        local_server_tls=local_server_tls,
        reverse_proxy=reverse_proxy,
        web_debugger_port=web_debugger_port,
        force=force,
    )

    if error:
        return json.dumps(
            {"error": f"Failed to start tunnel: {error}", "tunnel_id": tunnel_id}
        )

    tunnel_info = tunnel_manager.get_tunnel_info(tunnel_id)
    return json.dumps(
        {"status": "started", "tunnel_id": tunnel_id, "tunnel": tunnel_info}
    )


def handle_stop_tunnel(args: dict) -> str:
    """Stop a tunnel. If it's a file share tunnel, also stop the WebDAV server."""
    tunnel_id = args.get("tunnel_id")
    if not tunnel_id:
        return json.dumps({"error": "tunnel_id is required"})

    # Check if this tunnel is associated with a file share
    file_share = webdav_manager.get_server_by_tunnel_id(tunnel_id)

    error = tunnel_manager.stop_tunnel(tunnel_id)
    if error:
        return json.dumps({"error": error})

    # If it was a file share tunnel, stop the WebDAV server too
    if file_share:
        webdav_manager.stop_server(file_share.server_id)
        return json.dumps({
            "status": "stopped",
            "tunnel_id": tunnel_id,
            "message": "Tunnel and associated file share stopped"
        })

    return json.dumps({"status": "stopped", "tunnel_id": tunnel_id})


def handle_list_tunnels(args: dict) -> str:
    """List all tunnels, marking any that are file shares."""
    tunnels = tunnel_manager.list_tunnels()

    # Mark tunnels that are file shares
    for tunnel in tunnels:
        tunnel_id = tunnel.get("tunnel_id")
        file_share = webdav_manager.get_server_by_tunnel_id(tunnel_id)
        if file_share:
            tunnel["is_file_share"] = True
            tunnel["share_id"] = file_share.server_id
            tunnel["directory"] = file_share.directory

    return json.dumps({"tunnels": tunnels})


def handle_get_tunnel_info(args: dict) -> str:
    """Get tunnel info."""
    tunnel_id = args.get("tunnel_id")
    if not tunnel_id:
        return json.dumps({"error": "tunnel_id is required"})

    info = tunnel_manager.get_tunnel_info(tunnel_id)
    if not info:
        return json.dumps({"error": f"Tunnel '{tunnel_id}' not found"})

    return json.dumps(info)


# Token handlers

def handle_add_token(args: dict) -> str:
    """Add a token."""
    name = args.get("name")
    token = args.get("token")

    if not name or not token:
        return json.dumps({"error": "name and token are required"})

    error = add_token(
        name=name,
        token=token,
        domain=args.get("domain"),
        port=args.get("port"),
        token_type=args.get("type"),
    )

    if error:
        return json.dumps({"error": error})

    return json.dumps({"status": "added", "name": name})


def handle_remove_token(args: dict) -> str:
    """Remove a token."""
    name = args.get("name")
    if not name:
        return json.dumps({"error": "name is required"})

    error = remove_token(name)
    if error:
        return json.dumps({"error": error})

    return json.dumps({"status": "removed", "name": name})


def handle_list_tokens(args: dict) -> str:
    """List tokens."""
    tokens = list_tokens()
    return json.dumps({"tokens": tokens})


def handle_update_token(args: dict) -> str:
    """Update a token."""
    name = args.get("name")
    if not name:
        return json.dumps({"error": "name is required"})

    error = update_token(
        name=name,
        token=args.get("token"),
        domain=args.get("domain"),
        port=args.get("port"),
        token_type=args.get("type"),
    )

    if error:
        return json.dumps({"error": error})

    return json.dumps({"status": "updated", "name": name})


def create_server() -> Server:
    """Create the MCP server."""
    server = Server("pinggy-mcp")

    @server.list_tools()
    async def list_tools():
        return TOOLS

    @server.call_tool()
    async def call_tool(name: str, arguments: dict):
        result = await handle_tool_call(name, arguments)
        return [TextContent(type="text", text=result)]

    return server
