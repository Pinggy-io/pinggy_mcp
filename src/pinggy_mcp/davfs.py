"""WebDAV file sharing server integration."""

import os
import socket
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from wsgidav.dc.base_dc import BaseDomainController
from wsgidav.wsgidav_app import WsgiDAVApp
from wsgiref.simple_server import WSGIServer, make_server


class _NullDomainController(BaseDomainController):
    """Domain controller that allows all access (no authentication)."""

    def get_domain_realm(self, path_info, environ):
        return "pinggy-mcp"

    def require_authentication(self, realm, environ):
        return False

    def basic_auth_user(self, realm, user_name, password, environ):
        return True

    def supports_http_digest_auth(self):
        return False


@dataclass
class WebDAVServer:
    """Information about a running WebDAV server."""

    server_id: str
    directory: str
    port: int
    status: str  # "running", "stopped", "error"
    error_message: Optional[str] = None
    httpd: Optional[Any] = None  # WSGIServer instance
    thread: Optional[threading.Thread] = None
    tunnel_id: Optional[str] = None  # Pinggy tunnel ID if created
    tunnel_urls: Optional[list[str]] = None
    username: Optional[str] = None
    password: Optional[str] = None


def find_free_port(start_port: int = 8765) -> int:
    """Find an available port, starting from start_port."""
    for port in range(start_port, start_port + 100):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.bind(("127.0.0.1", port))
            s.close()
            return port
        except OSError:
            continue
    raise RuntimeError("No free ports available")


class WebDAVManager:
    """Manages multiple WebDAV server instances."""

    def __init__(self):
        self.servers: dict[str, WebDAVServer] = {}

    def start_server(
        self,
        directory: str,
        port: int = 0,
        username: Optional[str] = None,
        password: Optional[str] = None,
    ) -> tuple[str, Optional[str]]:
        """
        Start a WebDAV server on the given directory.
        Returns: (server_id, error_message)
        error_message is None if successful.
        """
        server_id = str(uuid.uuid4())[:8]

        # Validate directory
        dir_path = Path(directory).expanduser().resolve()
        if not dir_path.exists():
            return server_id, f"Directory not found: {directory}"

        if not dir_path.is_dir():
            return server_id, f"Not a directory: {directory}"

        if not os.access(dir_path, os.R_OK):
            return server_id, f"Permission denied: {directory}"

        # Find free port if not specified
        if port == 0:
            try:
                port = find_free_port()
            except RuntimeError as e:
                return server_id, str(e)

        try:
            # Check if port is available
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.bind(("127.0.0.1", port))
            s.close()
        except OSError:
            return server_id, f"Port {port} is already in use"

        try:
            # Create WebDAV app - NO AUTH by default
            if username and password:
                # Use simple_dc with user_mapping for basic auth
                config = {
                    "provider_mapping": {"/": str(dir_path)},
                    "verbose": False,
                    "simple_dc": {
                        "user_mapping": {"/": {username: {"password": password}}}
                    },
                }
            else:
                # No authentication — use NullDomainController
                config = {
                    "provider_mapping": {"/": str(dir_path)},
                    "verbose": False,
                    "http_authenticator": {
                        "domain_controller": _NullDomainController,
                        "accept_basic": True,
                        "accept_digest": False,
                        "default_to_digest": False,
                    },
                }
            app = WsgiDAVApp(config)

            # Create WSGI server
            httpd = make_server("127.0.0.1", port, app)

            # Start in background thread
            def serve():
                try:
                    httpd.serve_forever()
                except Exception as e:
                    server_obj = self.servers.get(server_id)
                    if server_obj:
                        server_obj.status = "error"
                        server_obj.error_message = str(e)

            thread = threading.Thread(target=serve, daemon=True)
            thread.start()

            # Store server info
            self.servers[server_id] = WebDAVServer(
                server_id=server_id,
                directory=str(dir_path),
                port=port,
                status="running",
                httpd=httpd,
                thread=thread,
                username=username,
                password=password,
            )

            return server_id, None

        except Exception as e:
            return server_id, f"Failed to start WebDAV server: {e}"

    def stop_server(self, server_id: str) -> Optional[str]:
        """Stop a WebDAV server. Returns error message if not found."""
        if server_id not in self.servers:
            return f"Server '{server_id}' not found"

        server = self.servers[server_id]

        try:
            if server.httpd:
                server.httpd.shutdown()
                server.httpd.server_close()
            server.status = "stopped"
            return None
        except Exception as e:
            return f"Error stopping server: {e}"

    def list_servers(self) -> list[dict[str, Any]]:
        """List all active WebDAV servers (exclude stopped ones)."""
        result = []
        for server in self.servers.values():
            # Skip stopped servers
            if server.status == "stopped":
                continue

            entry = {
                "server_id": server.server_id,
                "directory": server.directory,
                "port": server.port,
                "status": server.status,
                "webdav_url": f"dav://127.0.0.1:{server.port}",
            }
            if server.error_message:
                entry["error"] = server.error_message
            if server.tunnel_id:
                entry["tunnel_id"] = server.tunnel_id
                entry["tunnel_urls"] = server.tunnel_urls or []
            if server.username:
                entry["auth"] = "basic"
            result.append(entry)
        return result

    def get_server(self, server_id: str) -> Optional[WebDAVServer]:
        """Get server by ID."""
        return self.servers.get(server_id)

    def get_server_by_tunnel_id(self, tunnel_id: str) -> Optional[WebDAVServer]:
        """Find WebDAV server by its tunnel ID."""
        for server in self.servers.values():
            if server.tunnel_id == tunnel_id:
                return server
        return None

    def set_tunnel_info(
        self, server_id: str, tunnel_id: str, tunnel_urls: list[str]
    ) -> Optional[str]:
        """Link a tunnel to a WebDAV server."""
        if server_id not in self.servers:
            return f"Server '{server_id}' not found"

        server = self.servers[server_id]
        server.tunnel_id = tunnel_id
        server.tunnel_urls = tunnel_urls
        return None
