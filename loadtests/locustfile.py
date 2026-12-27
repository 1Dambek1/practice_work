"""Headless: locust -f loadtests/locustfile.py --host http://127.0.0.1:8000 ..."""
import os
import random

from locust import HttpUser, LoadTestShape, between, task


class ShopUser(HttpUser):
    wait_time = between(0.1, 0.3)

    @task(1)
    def health(self):
        with self.client.get("/health", timeout=15, catch_response=True) as response:
            if response.status_code == 200 and response.json() != {"status": "ok"}:
                response.failure("Invalid health response")

    @task(3)
    def products(self):
        with self.client.get("/api/products?limit=25", name="/api/products", timeout=15,
                             catch_response=True) as response:
            if response.status_code == 200 and len(response.json()) != 25:
                response.failure("Expected 25 products")

    @task(6)
    def orders(self):
        uid = random.randint(1, 100)
        with self.client.get(f"/api/orders?user_id={uid}&limit=25", name="/api/orders", timeout=15,
                             catch_response=True) as response:
            if response.status_code == 200:
                rows = response.json()
                if len(rows) != 25 or any(r["user_id"] != uid or r["total_cents"] <= 0
                                          for r in rows):
                    response.failure("Invalid orders response")


# Shape is defined only for the spike scenario; normal runs respect -u/-r/-t.
if os.getenv("LOAD_PROFILE") == "spike":
    class Spike(LoadTestShape):
        def tick(self):
            elapsed = self.get_run_time()
            for end, users, rate in [(10, 5, 5), (25, 50, 50), (40, 5, 50)]:
                if elapsed < end:
                    return users, rate
            return None
