"""Operations on the live SQLShell window, called only from the GUI thread."""
import json
import uuid

from PyQt6.QtGui import QTextCursor


def tab_id(tab):
    if not hasattr(tab, "_mcp_id"):
        tab._mcp_id = uuid.uuid4().hex
    return tab._mcp_id


def revision(tab):
    return str(tab.query_edit.document().revision())


def results(tab, offset=0, limit=50):
    if offset < 0 or not 1 <= limit <= 200:
        raise ValueError("Use offset >= 0 and limit between 1 and 200")
    frame = tab.current_df
    if frame is None:
        raise ValueError("No results in this tab")
    page = frame.iloc[offset:offset + limit]
    data = json.loads(page.to_json(orient="split", date_format="iso", index=False))
    return {"columns": data["columns"], "rows": data["data"],
            "offset": offset, "total_rows": len(frame)}


def perform(window, operation, args, approve):
    if operation == "snapshot":
        from .mcp_profiles import snapshot
        return snapshot(window, **args)
    tabs = window.tab_widget
    active = tabs.currentWidget()
    opened = {tab_id(tabs.widget(i)): i for i in range(tabs.count())}
    if operation == "list_tabs":
        return {"active": tab_id(active) if active else None,
                "tabs": [{"tab_id": key, "title": tabs.tabText(i)}
                         for key, i in opened.items()]}
    if operation == "list_tables":
        db = window.db_manager
        return {"tables": [{"name": name, "columns": list(db.table_columns.get(name, []))}
                           for name in db.loaded_tables]}

    target = args.get("tab_id")
    if operation == "write_sql" and not target:
        if args.get("revision"):
            raise ValueError("Supply tab_id when replacing SQL")
        tab = window.add_tab()
    else:
        tab = tabs.widget(opened[target]) if target in opened else None
        if not target and operation in ("read_editor", "read_results"):
            tab = active
        if tab is None:
            raise ValueError("No such tab. Call list_tabs again.")
        if operation in ("write_sql", "execute_sql") and args.get("revision") != revision(tab):
            raise ValueError("Editor changed. Read the editor again before proceeding.")

    editor = tab.query_edit
    if operation == "read_editor":
        return {"tab_id": tab_id(tab), "revision": revision(tab),
                "sql": tab.get_query_text(),
                "selection": editor.textCursor().selectedText().replace("\u2029", "\n")}
    if operation == "write_sql":
        tabs.setCurrentWidget(tab)
        cursor = editor.textCursor()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(args["sql"])
        editor.setTextCursor(cursor)
        return {"tab_id": tab_id(tab), "revision": revision(tab)}
    if operation == "read_results":
        return results(tab, args["offset"], args["limit"])
    if operation == "execute_sql":
        sql = tab.get_query_text()
        if not sql.strip() or not approve(sql):
            raise ValueError("SQL execution was not approved")
        if tabs.indexOf(tab) < 0 or tab.get_query_text() != sql:
            raise ValueError("Editor changed during approval")
        tabs.setCurrentWidget(tab)
        frame = window.db_manager.execute_query(sql)
        window.populate_table(frame)
        tab.is_preview_mode = False
        tab.preview_table_name = None
        window._update_query_history(sql)
        return results(tab)
    raise ValueError("Unknown MCP operation")
