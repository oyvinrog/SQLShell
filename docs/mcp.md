# Use SQLShell from an AI client

SQLShell includes a local Model Context Protocol (MCP) server on Python 3.10
and newer. It starts **off** every time you launch SQLShell. For a source
checkout, install the updated dependencies with `python -m pip install -e .`.

1. Open the data you want to work with in SQLShell.
2. Click the red **MCP Off** control at the bottom right and choose **Start MCP**.
3. Click the green **MCP On** control and choose the copy action for your client.
   Green means the server is listening. It does not indicate a connected client.
4. Merge the copied settings into your private client configuration. Keep other
   servers and settings intact. Reload the client and check that SQLShell appears
   in its tools.
5. Choose **MCP On → Stop MCP** when finished. Closing SQLShell also stops it.

| Client | Where to use the copied settings |
| --- | --- |
| [Codex](https://developers.openai.com/codex/config-reference/) | Add the TOML section to `~/.codex/config.toml`. Check with `codex mcp get sqlshell`. |
| [OpenCode](https://opencode.ai/docs/mcp-servers/) | Merge the remote server into your user-level `opencode.jsonc`. For versions that use a flat `mcp` object, put the `sqlshell` entry directly under `mcp`. |
| [Claude Code](https://code.claude.com/docs/en/mcp) | Merge the HTTP entry into your private `mcpServers` configuration, or use `claude mcp add-json sqlshell` with the inner server object. |

Other local Streamable HTTP clients can use `http://127.0.0.1:8765/mcp` and
an `Authorization` header with the value `Bearer <token>`. Copy the token from
the menu. Clients must have access to the desktop's loopback interface. Requests
with a browser Origin header are rejected. If the port is occupied, stop the
other listener before starting SQLShell MCP.

## Try a profiling workflow

> List my tables. Check orders and customers for foreign keys, then profile
> the distribution of order amounts. Explain which findings came from samples.
> Draft a join in a new tab, leaving my current SQL intact. Wait for me to
> review it before requesting execution.

| Tool | What it does |
| --- | --- |
| `list_tables` | Lists registered tables and cached columns. Preview unloaded tables in SQLShell first. |
| `list_tabs`, `read_editor` | Find the active tab and read SQL, selected text and the editor revision. |
| `write_sql` | Opens a new tab by default. Supply the tab ID and matching revision to replace text. Use Undo to revert. |
| `execute_sql` | Requests approval to run the entire specified revision on the live connection. Returns up to 50 rows and displays the result in SQLShell. |
| `read_results` | Pages through the last result in a tab, up to 200 rows at a time. Editing SQL does not refresh that result. |
| `profile_data` | Runs entropy, distributions, keys, similarity or column importance on a loaded table or a tab's results. Choose `column` and provide a target column for importance scores. |
| `profile_foreign_keys` | Checks two loaded tables for plausible joins and integrity violations. |

Profiles return structured data. Each uses the first 10,000 rows per input
(1,000 for similarity), with a `truncated` flag. For more than 32 columns, query a
subset first. Key combinations, dependencies and relationships are each capped
at 100 findings. Check proposed keys and joins against the full data before
relying on them.

## Access and credentials

Anyone with the token and local access can read editor text, data and results,
and edit SQL while MCP is on. Connect only trusted clients. The client may send
data to its model provider. Keep copied credentials out of repositories, shared
settings and chat. A fresh token is generated on each app launch. Stopping and
starting within the same window preserves it. To reuse settings across launches,
supply a private random `SQLSHELL_MCP_TOKEN` in SQLShell's environment, for
example a value generated with `python -c "import secrets; print(secrets.token_urlsafe(32))"`.

Review the full SQL in the desktop prompt. Approval permits all statements
in that editor, including writes and file access. Cancel is the default and
the prompt expires after 55 seconds. Queries use the same connection as manual
SQL and may block the UI. Result paging limits what is sent per call, not how
much data DuckDB processes. If a client times out, check SQLShell before retrying.
