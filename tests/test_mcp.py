"""Exercise the real Qt window over a loopback MCP connection."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import time

import pandas as pd
import pytest

pytest.importorskip("mcp")
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from sqlshell import SQLShell
from sqlshell.mcp_control import client_config
from sqlshell.mcp_profiles import profile, snapshot
from sqlshell.mcp_tools import perform


@pytest.fixture
def shell(qapp):
    window = SQLShell()
    window.mcp_control.port = 0
    window.db_manager.register_dataframe(pd.DataFrame({
        "id": range(80), "amount": [n % 5 for n in range(80)],
        "group_id": [n % 4 for n in range(80)]}), "orders")
    window.db_manager.register_dataframe(pd.DataFrame({"group_id": range(4)}), "groups")
    yield window
    window.mcp_control.shutdown()
    window.db_manager.close_connection()
    window.deleteLater()
    qapp.processEvents()


def wait_for(qapp, condition, timeout=12):
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "Timed out waiting for Qt or MCP"
        qapp.processEvents()
        time.sleep(0.01)


async def exercise(url, token):
    async with httpx.AsyncClient(trust_env=False) as http:
        assert (await http.post(url)).status_code == 403
        http.headers["Authorization"] = f"Bearer {token}"
        assert (await http.post(url, headers={"Origin": "https://example.org"})).status_code == 403
        async with streamable_http_client(url, http_client=http) as (reader, writer, _):
            async with ClientSession(reader, writer) as client:
                await client.initialize()

                async def call(tool, **args):
                    response = await client.call_tool(tool, args)
                    assert not response.isError, response.content
                    return response.structuredContent

                assert len((await client.list_tools()).tools) == 8
                assert len((await call("list_tables"))["tables"]) == 2
                draft = await call("write_sql", sql="SELECT * FROM orders ORDER BY id")
                assert (await call("list_tabs"))["active"] == draft["tab_id"]
                assert (await call("read_editor"))["sql"].startswith("SELECT")
                assert (await call("execute_sql", **draft))["total_rows"] == 80
                assert (await call("read_results", offset=79))["rows"] == [[79, 4, 3]]
                assert (await call("profile_data", kind="entropy"))["findings"]
                scores = await call("profile_data", kind="column", table="orders", column="amount")
                assert scores["findings"]
                joins = await call("profile_foreign_keys", left="groups", right="orders")
                assert joins["relationships"]


def test_mcp_roundtrip(qapp, shell, monkeypatch):
    control = shell.mcp_control
    monkeypatch.setattr(control, "approve", lambda sql: sql.startswith("SELECT"))
    assert control.text() == "MCP Off"
    control.start()
    wait_for(qapp, lambda: control.text() == "MCP On")
    control.port = control.worker.port
    with ThreadPoolExecutor(max_workers=1) as pool:
        task = pool.submit(asyncio.run, exercise(control.worker.url, control.token))
        wait_for(qapp, task.done, 30)
        task.result()
    control.stop()
    wait_for(qapp, lambda: control.worker is None)
    assert control.text() == "MCP Off"
    control.start()
    wait_for(qapp, lambda: control.text() == "MCP On")
    control.shutdown()
    wait_for(qapp, lambda: control.worker is None)


def test_edits_and_approval(shell):
    def call(operation, **args):
        return perform(shell, operation, args, lambda sql: False)

    draft = call("write_sql", sql="SELECT 1")
    updated = call("write_sql", sql="SELECT 2", **draft)
    with pytest.raises(ValueError, match="changed"):
        call("write_sql", sql="SELECT 3", **draft)
    with pytest.raises(ValueError, match="not approved"):
        call("execute_sql", **updated)
    assert shell.get_current_tab().current_df is None
    shell.get_current_tab().query_edit.undo()
    assert call("read_editor")["sql"] == "SELECT 1"
    with pytest.raises(ValueError, match="loaded table"):
        snapshot(shell, "orders; SELECT 1", "", 10)


@pytest.mark.parametrize("kind,key", [
    ("keys", "unique_combinations"), ("entropy", "findings"),
    ("distributions", "findings"), ("similarity", "similar_rows"), ("column", "findings"),
])
def test_profilers(shell, kind, key):
    report = profile(kind, snapshot(shell, "orders", "", 60), "amount")
    assert report["truncated"] and report["rows_analyzed"] == 60
    assert report[key]
    json.dumps(report, allow_nan=False)


def test_client_settings():
    for client in ("Claude Code", "Codex", "OpenCode"):
        config = client_config(client, "http://127.0.0.1:8765/mcp", "example")
        assert "Bearer example" in config
        if client != "Codex":
            json.loads(config)
