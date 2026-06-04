"""Entry point for pinggy-mcp."""

import asyncio
import signal

import mcp.server.stdio
from mcp.server.lowlevel import NotificationOptions
from mcp.server.models import InitializationOptions

from .server import create_server, oauth_manager, tunnel_manager, webdav_manager


def cleanup():
    """Clean up all resources on shutdown."""
    # Stop all tunnels
    for tunnel_info in list(tunnel_manager.tunnels.values()):
        if tunnel_info.tunnel_object:
            try:
                tunnel_info.tunnel_object.stop()
            except Exception:
                pass

    # Stop all WebDAV servers
    for server_id in list(webdav_manager.servers.keys()):
        try:
            webdav_manager.stop_server(server_id)
        except Exception:
            pass


async def _run() -> None:
    # Load OAuth session from disk
    oauth_manager.load_from_disk()

    # Set up signal handlers for graceful shutdown
    loop = asyncio.get_event_loop()

    def signal_handler(signum, frame):
        cleanup()
        loop.stop()

    signal.signal(signal.SIGTERM, signal_handler)
    signal.signal(signal.SIGINT, signal_handler)

    server = create_server()
    async with mcp.server.stdio.stdio_server() as (read_stream, write_stream):
        try:
            await server.run(
                read_stream,
                write_stream,
                InitializationOptions(
                    server_name="pinggy-mcp",
                    server_version="0.1.0",
                    capabilities=server.get_capabilities(
                        notification_options=NotificationOptions(),
                        experimental_capabilities={},
                    ),
                ),
            )
        finally:
            cleanup()


def main() -> None:
    asyncio.run(_run())


if __name__ == "__main__":
    main()
