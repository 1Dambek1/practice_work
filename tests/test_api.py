import pytest
from fastapi.testclient import TestClient

from app import main


@pytest.fixture(params=["baseline", "fixed"])
def client(tmp_path, monkeypatch, request):
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "test.sqlite3")
    monkeypatch.setattr(main, "MODE", request.param)
    with TestClient(main.app) as client:
        yield client


def test_health_and_products(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert len(client.get("/api/products?limit=25").json()) == 25


@pytest.mark.parametrize("uid,limit", [(1, 1), (50, 25), (100, 100)])
def test_same_results_and_query_count(client, uid, limit):
    with main.connection() as db:
        statements = []
        db.set_trace_callback(statements.append)
        baseline = main.fetch_orders(db, uid, limit, "baseline")
        assert len(statements) == limit + 1
        statements.clear()
        fixed = main.fetch_orders(db, uid, limit, "fixed")
        assert len(statements) == 1
    assert fixed == baseline
    assert len(fixed) == limit
    assert all(row["user_id"] == uid and row["total_cents"] > 0 for row in fixed)


@pytest.mark.parametrize("url", ["/api/orders?user_id=0", "/api/orders?user_id=101",
                                      "/api/orders?limit=0", "/api/orders?limit=101",
                                      "/api/products?limit=101"])
def test_validation(client, url):
    assert client.get(url).status_code == 422


def test_orders_response(client):
    response = client.get("/api/orders?user_id=5&limit=25")
    assert response.status_code == 200
    assert float(response.headers["X-Process-Time-Ms"]) >= 0
    assert len(response.json()) == 25
    assert response.json()[0] == {"id": 5, "user_id": 5,
                                  "total_cents": 2356, "item_count": 9}
