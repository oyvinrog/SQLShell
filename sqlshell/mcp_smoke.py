"""Exercise the desktop MCP server in an installed or frozen SQLShell build."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import time


async def check_client(url, token):
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    headers = {"Authorization": f"Bearer {token}"}
    async with httpx.AsyncClient(headers=headers, trust_env=False) as http:
        async with streamable_http_client(url, http_client=http) as (reader, writer, _):
            async with ClientSession(reader, writer) as client:
                await client.initialize()
                tools = {tool.name for tool in (await client.list_tools()).tools}
                required = {"list_tabs", "list_tables", "read_editor", "write_sql",
                            "execute_sql", "read_results", "profile_data", "profile_foreign_keys"}
                if required - tools:
                    raise RuntimeError(f"Missing MCP tools: {required - tools}")
                response = await client.call_tool("list_tabs", {})
                if response.isError or "tabs" not in (response.structuredContent or {}):
                    raise RuntimeError("MCP could not read the desktop tabs")


def check_desktop(app, window, expected_version):
    from sqlshell import __version__
    from sqlshell.mcp_server import MCPServer
    import secrets

    if __version__ != expected_version:
        raise RuntimeError(f"Expected {expected_version}, found {__version__}")
    control = window.mcp_control
    worker = MCPServer(secrets.token_urlsafe(32), port=0)
    control.worker = worker
    worker.request.connect(control.handle)
    worker.ready.connect(control.started)
    worker.start()
    try:
        deadline = time.monotonic() + 45
        while not (worker.server and worker.server.started):
            app.processEvents()
            if worker.error or time.monotonic() >= deadline:
                raise RuntimeError(worker.error or "MCP startup timed out")
            time.sleep(0.01)
        with ThreadPoolExecutor(max_workers=1) as pool:
            check = pool.submit(asyncio.run, check_client(worker.url, worker.token))
            while not check.done():
                app.processEvents()
                time.sleep(0.01)
            check.result()
    finally:
        control.shutdown()
        window.db_manager.close_connection()
