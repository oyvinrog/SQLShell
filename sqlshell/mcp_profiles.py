"""Bounded snapshots for SQLShell's existing profilers."""
import json


def snapshot(window, table, tab_id, limit):
    if table and tab_id:
        raise ValueError("Choose a table or a result tab")
    if table:
        db = window.db_manager
        if table not in db.loaded_tables:
            raise ValueError("Choose a loaded table from list_tables")
        if table in window.tables_list.tables_needing_reload:
            raise ValueError("Reload this table in SQLShell before profiling")

        def quote(name):
            return '"' + name.replace('"', '""') + '"'

        name = quote(table)
        source = db.loaded_tables[table]
        if source.startswith("database:"):
            name = quote(source.split(":")[1]) + "." + name
        frame = db.conn.execute(f"SELECT * FROM {name} LIMIT {limit + 1}").fetchdf()
    else:
        from .mcp_tools import tab_id as identifier
        tabs = window.tab_widget
        tab = tabs.currentWidget()
        if tab_id:
            tab = next((tabs.widget(i) for i in range(tabs.count())
                        if identifier(tabs.widget(i)) == tab_id), None)
        frame = tab.current_df if tab else None
    if frame is None or frame.empty:
        raise ValueError("No data to profile")
    if len(frame.columns) > 32:
        raise ValueError("Select at most 32 columns in a query tab before profiling")
    return frame.head(limit).copy().reset_index(drop=True), len(frame) > limit


def profile(kind, sample, column=""):
    frame, truncated = sample
    report = {"profile": kind, "rows_analyzed": len(frame), "truncated": truncated}
    if kind == "keys":
        from .utils.profile_keys import profile as keys
        dependencies, combos, *_ = keys(frame)
        report["unique_combinations"] = [name for name, _, _, key in combos if key][:100]
        report["dependencies"] = [{"from": lhs, "to": rhs} for lhs, rhs in dependencies[:100]]
    elif kind == "similarity":
        from .utils.profile_similarity import SimilarityProfiler
        analysis = SimilarityProfiler().profile(frame)
        if "error" in analysis:
            raise ValueError(analysis["error"])
        for key in ("similar_rows", "dissimilar_rows", "similar_columns", "dissimilar_columns"):
            report[key] = analysis[key]
    else:
        if kind == "entropy":
            from .utils.profile_entropy import profile as analyze
            data = analyze(frame)
        elif kind == "distributions":
            from .utils.profile_distributions import profile as analyze
            data = analyze(frame)
        elif kind == "column":
            from .utils.profile_column import ExplainerThread
            if column not in frame.columns:
                raise ValueError("Specify a target column from the dataset")
            # Already running in a worker. Capture the existing profiler's output directly.
            worker = ExplainerThread(frame, column)
            output, errors = [], []
            worker.result.connect(output.append)
            worker.error.connect(errors.append)
            worker.run()
            if not output:
                raise ValueError(errors[0] if errors else "No importance scores available")
            data = output[0]
        else:
            raise ValueError("Unknown profiler")
        report["findings"] = json.loads(data.to_json(orient="records", date_format="iso"))
    return report


def relationships(names, samples):
    from .utils.profile_foreign_keys import find_foreign_keys, profile_referential_integrity
    frames = [frame for frame, _ in samples]
    keys = find_foreign_keys(frames, names)
    checks = profile_referential_integrity(frames, names, keys)
    return {
        "samples": [{"table": name, "rows_analyzed": len(frame), "truncated": truncated}
                    for name, (frame, truncated) in zip(names, samples)],
        "relationships": [
            {"primary_table": pk, "primary_column": pcol, "foreign_table": fk,
             "foreign_column": fcol, "match_ratio": ratio,
             "violation_count": checks[pk, pcol, fk, fcol]["violation_count"]}
            for pk, pcol, fk, fcol, ratio in keys[:100]
        ],
    }
