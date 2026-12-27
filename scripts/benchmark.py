"""Run isolated localhost benchmarks. Run from repository root."""
import json
import os
import platform
import socket
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
REPORTS = ROOT / "reports"
REPORTS.mkdir(exist_ok=True)
with socket.socket() as probe:
    if probe.connect_ex(("127.0.0.1", 8000)) == 0:
        raise SystemExit("Port 8000 is occupied. Stop the existing API before benchmarking.")
metadata = {"timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "python": sys.version, "platform": platform.platform(),
            "cpu_count": os.cpu_count(), "workers": 1,
            "wait_time_seconds": [0.1, 0.3],
            "traffic_weights": {"health": 1, "products": 3, "orders": 6},
            "dataset": {"products": 500, "orders": 20000, "order_items": 100000}}
(REPORTS / "environment.json").write_text(json.dumps(metadata, indent=2))
for mode in ("baseline", "fixed"):
    # Fresh independent files prevent indexes from leaking into baseline.
    db = ROOT / "data" / f"benchmark_{mode}.sqlite3"
    if db.exists():
        db.unlink()
    env = {**os.environ, "APP_MODE": mode, "DB_PATH": str(db)}
    with (REPORTS / f"server_{mode}.log").open("w") as log:
        server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app",
                                   "--host", "127.0.0.1", "--port", "8000",
                                   "--no-access-log"], env=env, stdout=log, stderr=log)
        try:
            for attempt in range(100):
                try:
                    with urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=1):
                        break
                except OSError:
                    if server.poll() is not None:
                        raise RuntimeError(f"Server failed: see server_{mode}.log")
                    time.sleep(0.1)
            else:
                raise RuntimeError("Server did not start")
            for _ in range(3):
                for path in ("/health", "/api/products", "/api/orders"):
                    with urllib.request.urlopen("http://127.0.0.1:8000" + path, timeout=10) as r:
                        r.read()
            profiles = [("smoke", 1, 1, 10), ("steady", 10, 5, 30),
                        ("stress", 40, 10, 30), ("spike", 0, 0, 40)]
            if mode == "fixed":
                profiles.append(("stability", 15, 5, 60))
            for name, users, rate, seconds in profiles:
                print(f"Running {mode}/{name} ({seconds}s)", flush=True)
                prefix = REPORTS / f"{mode}_{name}"
                args = [sys.executable, "-m", "locust", "-f", "loadtests/locustfile.py",
                        "--host", "http://127.0.0.1:8000", "--headless",
                        "--csv", str(prefix), "--csv-full-history", "--html", str(prefix) + ".html",
                        "--only-summary", "--stop-timeout", "10"]
                profile_env = {**os.environ}
                profile_env.pop("LOAD_PROFILE", None)
                if name == "spike":
                    profile_env["LOAD_PROFILE"] = "spike"
                else:
                    args += ["-u", str(users), "-r", str(rate), "-t", f"{seconds}s"]
                with prefix.with_suffix(".log").open("w") as output:
                    subprocess.run(args, env=profile_env, stdout=output, stderr=output,
                                   check=True)
        finally:
            server.terminate()
            try:
                server.wait(timeout=15)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()
print("All scenarios completed", flush=True)
