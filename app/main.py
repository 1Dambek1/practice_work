"""Учебный API: одинаковый контракт, две реализации чтения заказов."""
import os
import sqlite3
import time
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path

from fastapi import FastAPI, Query

MODE = os.getenv("APP_MODE", "fixed")
if MODE not in {"baseline", "fixed"}:
    raise ValueError("APP_MODE must be baseline or fixed")
DB_PATH = Path(os.getenv("DB_PATH", f"data/{MODE}.sqlite3"))


@contextmanager
def connection():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    try:
        yield db
    finally:
        db.close()


def initialize():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with connection() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL, price_cents INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS order_items (
                id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL,
                product_id INTEGER NOT NULL, quantity INTEGER NOT NULL);
        """)
        if not db.execute("SELECT 1 FROM products LIMIT 1").fetchone():
            db.executemany("INSERT INTO products VALUES (?, ?, ?)",
                           [(i, f"Product {i}", 100 + i * 7) for i in range(1, 501)])
            db.executemany("INSERT INTO orders VALUES (?, ?)",
                           [(i, (i - 1) % 100 + 1) for i in range(1, 20001)])
            db.executemany("INSERT INTO order_items VALUES (?, ?, ?, ?)",
                           [(i, (i - 1) // 5 + 1, (i - 1) % 500 + 1, i % 3 + 1)
                            for i in range(1, 100001)])
        if MODE == "fixed":
            db.executescript("""
                CREATE INDEX IF NOT EXISTS idx_orders_user_id ON orders(user_id, id);
                CREATE INDEX IF NOT EXISTS idx_items_order_id ON order_items(order_id);
            """)
        db.commit()


@asynccontextmanager
async def lifespan(app):
    initialize()
    yield


app = FastAPI(title="Locust practice: shop API", lifespan=lifespan)


@app.middleware("http")
async def timing(request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Process-Time-Ms"] = f"{(time.perf_counter() - start) * 1000:.3f}"
    return response


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/products")
def products(limit: int = Query(25, ge=1, le=100)):
    with connection() as db:
        return [dict(row) for row in db.execute(
            "SELECT id, name, price_cents FROM products ORDER BY id LIMIT ?", (limit,))]


FIXED_SQL = """
    SELECT o.id, o.user_id, SUM(i.quantity * p.price_cents) AS total_cents,
           SUM(i.quantity) AS item_count
    FROM (SELECT id, user_id FROM orders WHERE user_id = ? ORDER BY id LIMIT ?) o
    JOIN order_items i ON i.order_id = o.id
    JOIN products p ON p.id = i.product_id
    GROUP BY o.id, o.user_id ORDER BY o.id
"""


def fetch_orders(db, user_id, limit, mode):
    if mode == "fixed":
        return [dict(row) for row in db.execute(FIXED_SQL, (user_id, limit))]
    orders = db.execute(
        "SELECT id, user_id FROM orders WHERE user_id = ? ORDER BY id LIMIT ?",
        (user_id, limit)).fetchall()
    result = []
    for order in orders:
        summary = db.execute("""
            SELECT SUM(i.quantity * p.price_cents) AS total_cents,
                   SUM(i.quantity) AS item_count
            FROM order_items i JOIN products p ON p.id = i.product_id
            WHERE i.order_id = ?
        """, (order["id"],)).fetchone()
        result.append({**dict(order), **dict(summary)})
    return result


@app.get("/api/orders")
def orders(user_id: int = Query(1, ge=1, le=100),
           limit: int = Query(25, ge=1, le=100)):
    with connection() as db:
        return fetch_orders(db, user_id, limit, MODE)
