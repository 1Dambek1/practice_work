"""Collect SQL trace, EXPLAIN and timings without concurrent HTTP traffic."""
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import main

results = {}
for label, mode, indexed in [("baseline", "baseline", False),
                             ("indexes_only", "baseline", True),
                             ("fixed", "fixed", True)]:
    main.DB_PATH = Path(f"data/diagnose_{label}.sqlite3")
    if main.DB_PATH.exists():
        main.DB_PATH.unlink()
    main.MODE = "fixed" if indexed else "baseline"
    main.initialize()
    with main.connection() as db:
        statements = []
        db.set_trace_callback(statements.append)
        data = main.fetch_orders(db, 50, 25, mode)
        db.set_trace_callback(None)
        samples = []
        for _ in range(30):
            start = time.perf_counter()
            assert main.fetch_orders(db, 50, 25, mode) == data
            samples.append((time.perf_counter() - start) * 1000)
        results[label] = {"sql_count": len(statements), "median_ms": statistics.median(samples),
                          "samples_ms": samples,
                          "items_query_plan": [list(r) for r in db.execute(
                              "EXPLAIN QUERY PLAN SELECT * FROM order_items WHERE order_id = 1")],
                          "orders_query_plan": [list(r) for r in db.execute(
                              "EXPLAIN QUERY PLAN SELECT * FROM orders WHERE user_id = 50 ORDER BY id LIMIT 25")],
                          "fixed_query_plan": [list(r) for r in db.execute(
                              "EXPLAIN QUERY PLAN " + main.FIXED_SQL, (50, 25))],
                          "trace": statements}
Path("reports/diagnostics.json").write_text(json.dumps(results, indent=2))
print(json.dumps({k: {p: v[p] for p in ("sql_count", "median_ms", "items_query_plan")}
                  for k, v in results.items()}, indent=2))
