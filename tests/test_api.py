"""API FastAPI : contrat attendu par le front (services/api-service.ts)."""
import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from api import create_app  # noqa: E402


def order(i, **kw):
    base = {"id": f"CMD-{i:03d}", "client": f"Client {i % 3}", "zone": "Sousse",
            "lat": 35.80 + i * 0.01, "lon": 10.60 + i * 0.01, "charge_kg": 40.0 + i,
            "revenu_tnd": 30.0, "statut": "En attente"}
    base.update(kw)
    return base


@pytest.fixture
def client():
    return TestClient(create_app(":memory:"))


def test_starts_empty(client):
    assert client.get("/api/orders").json() == []


def test_save_then_list_replaces(client):
    assert client.post("/api/orders", json=[order(1), order(2)]).status_code == 200
    assert [o["id"] for o in client.get("/api/orders").json()] == ["CMD-001", "CMD-002"]
    client.post("/api/orders", json=[order(2), order(3)])
    assert [o["id"] for o in client.get("/api/orders").json()] == ["CMD-002", "CMD-003"]


def test_invalid_orders_are_rejected_with_422(client):
    assert client.post("/api/orders", json=[order(1, charge_kg=-5)]).status_code == 422
    assert client.post("/api/orders", json=[order(1, lat=95)]).status_code == 422
    r = client.post("/api/orders", json=[order(1), order(1)])
    assert r.status_code == 422 and "double" in r.json()["detail"]


def test_optimize_returns_front_contract(client):
    orders = [order(i) for i in range(1, 9)]
    client.post("/api/orders", json=orders)
    r = client.post("/api/optimize", json={"num_vehicles": 3, "capacity_kg": 200,
                                            "cost_per_km": 0.8, "orders": orders,
                                            "time_limit_s": 2})
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "OK" and data["dropped"] == []
    served = [s["id"] for rt in data["routes"] for s in rt["stops"]]
    assert sorted(served) == sorted(o["id"] for o in orders)
    for rt in data["routes"]:
        assert rt["load_kg"] <= rt["capacity_kg"]
        assert set(rt) >= {"vehicle_id", "distance_km", "load_kg", "capacity_kg", "est_hours",
                           "revenue_tnd", "cost_tnd", "net_tnd", "stops"}
    assert data["summary"]["vehicles_used"] == len(data["routes"])
    assert any("dépôt" in w.lower() for w in data["warnings"])


def test_optimize_with_nothing_pending_is_a_clear_error(client):
    r = client.post("/api/optimize", json={"num_vehicles": 1, "capacity_kg": 100, "cost_per_km": 1,
                                            "orders": [order(1, statut="Livré")]})
    assert r.status_code == 422 and "En attente" in r.json()["detail"]


def test_too_heavy_order_is_reported_not_crashing(client):
    orders = [order(1, charge_kg=900), order(2)]
    r = client.post("/api/optimize", json={"num_vehicles": 1, "capacity_kg": 200, "cost_per_km": 1,
                                            "orders": orders, "time_limit_s": 1})
    assert r.status_code == 200 and r.json()["dropped"] == ["CMD-001"]


def test_status_flow_and_proof(client):
    orders = [order(1), order(2)]
    client.post("/api/orders", json=orders)
    client.post("/api/optimize", json={"num_vehicles": 1, "capacity_kg": 500, "cost_per_km": 1,
                                        "orders": orders, "time_limit_s": 1})
    assert client.patch("/api/orders/CMD-001/status", json={"statut": "En route"}).status_code == 200
    assert client.patch("/api/orders/CMD-001/status", json={"statut": "Livré"}).status_code == 200
    # sans optimisation préalable, « En route » passe aussi par « planifiée » automatiquement
    client.post("/api/orders", json=[order(1), order(2), order(9)])
    assert client.patch("/api/orders/CMD-009/status", json={"statut": "En route"}).status_code == 200
    statuses = {o["id"]: o["statut"] for o in client.get("/api/orders").json()}
    assert statuses["CMD-001"] == "Livré" and statuses["CMD-009"] == "En route"
    proof = client.get("/api/proof").json()
    assert [p["commande"] for p in proof] == ["CMD-001"]


def test_delivered_order_is_final_and_unknown_order_404(client):
    client.post("/api/orders", json=[order(1)])
    client.patch("/api/orders/CMD-001/status", json={"statut": "Livré"})
    r = client.patch("/api/orders/CMD-001/status", json={"statut": "En route"})
    assert r.status_code == 409 and "définitive" in r.json()["detail"]
    assert client.patch("/api/orders/NOPE/status", json={"statut": "Livré"}).status_code == 404


def test_cors_allows_the_front(client):
    r = client.options("/api/orders", headers={"Origin": "http://localhost:3000",
                                               "Access-Control-Request-Method": "POST"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:3000"
