"""Tunnel manager for tracking active tunnels."""

import uuid
from dataclasses import dataclass
from typing import Any, Optional

import pinggy


@dataclass
class TunnelInfo:
    """Information about a tunnel."""

    tunnel_id: str
    forward_to: str
    tunnel_type: str
    urls: list[str]
    status: str  # "active", "stopped", "error"
    error_message: Optional[str] = None
    tunnel_object: Optional[Any] = None  # The actual pinggy.Tunnel object


class TunnelManager:
    """Manages active tunnels."""

    def __init__(self):
        self.tunnels: dict[str, TunnelInfo] = {}

    def start_tunnel(
        self,
        forward_to: str,
        tunnel_type: str = "http",
        token: Optional[str] = None,
        ip_whitelist: Optional[list[str]] = None,
        header_modification: Optional[list[dict[str, Any]]] = None,
        local_server_tls: bool = False,
        reverse_proxy: bool = True,
        web_debugger_port: Optional[int] = None,
        force: bool = False,
    ) -> tuple[str, Optional[str]]:
        """
        Start a tunnel and return (tunnel_id, error_message).
        error_message is None if successful.
        """
        # Check for existing tunnel to same forward_to (unless force=True)
        if not force:
            for tunnel_info in self.tunnels.values():
                if (
                    tunnel_info.forward_to == forward_to
                    and tunnel_info.tunnel_type == tunnel_type
                    and tunnel_info.status == "active"
                ):
                    return tunnel_info.tunnel_id, None  # Return existing tunnel

        tunnel_id = str(uuid.uuid4())[:8]

        try:
            # Build kwargs for start_tunnel
            kwargs = {
                "forwardto": forward_to,
                "type": tunnel_type,
            }

            if token:
                kwargs["token"] = token
            if ip_whitelist:
                kwargs["ipwhitelist"] = ip_whitelist
            if header_modification:
                kwargs["headermodification"] = header_modification
            if local_server_tls:
                kwargs["localservertls"] = True
            if not reverse_proxy:
                kwargs["reverseproxy"] = False
            if web_debugger_port:
                kwargs["webdebuggerport"] = web_debugger_port
            if force:
                kwargs["force"] = True

            # Start the tunnel
            tunnel_obj = pinggy.start_tunnel(**kwargs)

            # Extract URLs - may be empty initially, will be populated later
            urls = list(tunnel_obj.urls) if tunnel_obj.urls else []

            # Store tunnel info
            self.tunnels[tunnel_id] = TunnelInfo(
                tunnel_id=tunnel_id,
                forward_to=forward_to,
                tunnel_type=tunnel_type,
                urls=urls,
                status="active",
                tunnel_object=tunnel_obj,
            )

            # Try to get URLs if empty (give tunnel a moment to initialize)
            if not urls:
                import time
                for _ in range(5):  # Try 5 times with 200ms delay
                    time.sleep(0.2)
                    if tunnel_obj.urls:
                        urls = list(tunnel_obj.urls)
                        self.tunnels[tunnel_id].urls = urls
                        break

            return tunnel_id, None

        except Exception as e:
            error_msg = str(e)
            self.tunnels[tunnel_id] = TunnelInfo(
                tunnel_id=tunnel_id,
                forward_to=forward_to,
                tunnel_type=tunnel_type,
                urls=[],
                status="error",
                error_message=error_msg,
                tunnel_object=None,
            )
            return tunnel_id, error_msg

    def stop_tunnel(self, tunnel_id: str) -> Optional[str]:
        """Stop a tunnel. Returns error message if not found."""
        if tunnel_id not in self.tunnels:
            return f"Tunnel '{tunnel_id}' not found."

        tunnel_info = self.tunnels[tunnel_id]
        if tunnel_info.tunnel_object:
            try:
                tunnel_info.tunnel_object.stop()
            except Exception as e:
                return f"Error stopping tunnel: {e}"

        tunnel_info.status = "stopped"
        return None

    def list_tunnels(self) -> list[dict[str, Any]]:
        """List all tunnels (active and inactive)."""
        return [
            {
                "tunnel_id": info.tunnel_id,
                "forward_to": info.forward_to,
                "type": info.tunnel_type,
                "urls": info.urls,
                "status": info.status,
                "error": info.error_message,
            }
            for info in self.tunnels.values()
        ]

    def update_urls(self, tunnel_id: str) -> None:
        """Refresh URLs from the tunnel object (for live updates)."""
        if tunnel_id in self.tunnels and self.tunnels[tunnel_id].tunnel_object:
            try:
                urls = self.tunnels[tunnel_id].tunnel_object.urls
                if urls:
                    # Ensure it's always a list, not tuple or other iterable
                    self.tunnels[tunnel_id].urls = list(urls) if urls else []
            except Exception:
                pass

    def get_tunnel_info(self, tunnel_id: str) -> Optional[dict[str, Any]]:
        """Get info for a specific tunnel. Refreshes URLs from live tunnel object."""
        if tunnel_id not in self.tunnels:
            return None

        info = self.tunnels[tunnel_id]

        # Always refresh URLs from the tunnel object to ensure they're current
        self.update_urls(tunnel_id)

        return {
            "tunnel_id": info.tunnel_id,
            "forward_to": info.forward_to,
            "type": info.tunnel_type,
            "urls": info.urls,
            "status": info.status,
            "error": info.error_message,
        }
