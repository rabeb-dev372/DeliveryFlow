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


def add_vehicles(client, headers, count=3, capacity_kg=200.0, cost_per_km=0.8):
    for i in range(1, count + 1):
        r = client.post(
            "/api/vehicles",
            headers=headers,
            json={
                "id": f"V-{i}",
                "name": f"Véhicule {i}",
                "capacity_kg": capacity_kg,
                "cost_per_km": cost_per_km,
                "driver_day_cost": 0.0,
                "max_hours": 8.0,
            },
        )
        assert r.status_code == 201


@pytest.fixture
def client_and_headers():
    client = TestClient(create_app(":memory:"))
    r = client.post(
        "/api/register/company",
        json={
            "company_name": "Test Transport",
            "username": "manager@test.tn",
            "password": "Password123",
            "full_name": "Responsable Test",
        },
    )
    assert r.status_code == 201
    cid = r.json()["company_id"]
    return client, {"X-Company-Id": str(cid)}, r.json()


def test_requires_company_header(client_and_headers):
    client, _, _ = client_and_headers
    assert client.get("/api/orders").status_code == 400


def test_starts_empty(client_and_headers):
    client, headers, _ = client_and_headers
    assert client.get("/api/orders", headers=headers).json() == []


def test_save_then_list_replaces(client_and_headers):
    client, headers, _ = client_and_headers
    assert client.post("/api/orders", headers=headers, json=[order(1), order(2)]).status_code == 200
    assert [o["id"] for o in client.get("/api/orders", headers=headers).json()] == ["CMD-001", "CMD-002"]
    client.post("/api/orders", headers=headers, json=[order(2), order(3)])
    assert [o["id"] for o in client.get("/api/orders", headers=headers).json()] == ["CMD-002", "CMD-003"]


def test_invalid_orders_are_rejected_with_422(client_and_headers):
    client, headers, _ = client_and_headers
    assert client.post("/api/orders", headers=headers, json=[order(1, charge_kg=-5)]).status_code == 422
    assert client.post("/api/orders", headers=headers, json=[order(1, lat=95)]).status_code == 422
    r = client.post("/api/orders", headers=headers, json=[order(1), order(1)])
    assert r.status_code == 422 and "double" in r.json()["detail"]


def test_optimize_returns_front_contract_and_uses_saved_depot(client_and_headers):
    client, headers, user = client_and_headers
    add_vehicles(client, headers, count=3, capacity_kg=200.0, cost_per_km=0.8)
    orders = [order(i) for i in range(1, 9)]
    client.post("/api/orders", headers=headers, json=orders)

    # Sans dépôt sauvegardé : repli sur le centre avec avertissement
    r = client.post("/api/optimize", headers=headers, json={"orders": orders, "time_limit_s": 2})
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

    # Avec dépôt sauvegardé en base : plus d'avertissement de dépôt manquant
    d_put = client.put(
        "/api/depot",
        headers=headers,
        json={"username": user["username"], "depot_lat": 35.8256, "depot_lon": 10.6369},
    )
    assert d_put.status_code == 200
    d_get = client.get(f"/api/depot?username={user['username']}", headers=headers)
    assert d_get.status_code == 200 and d_get.json()["depot_lat"] == pytest.approx(35.8256)


def test_optimize_with_nothing_pending_or_no_vehicles_is_422(client_and_headers):
    client, headers, _ = client_and_headers
    r = client.post("/api/optimize", headers=headers, json={"orders": [order(1, statut="Livré")]})
    assert r.status_code == 422 and "En attente" in r.json()["detail"]
    r2 = client.post("/api/optimize", headers=headers, json={"orders": [order(1)]})
    assert r2.status_code == 422 and "véhicule" in r2.json()["detail"].lower()


def test_too_heavy_order_is_reported_not_crashing(client_and_headers):
    client, headers, _ = client_and_headers
    add_vehicles(client, headers, count=1, capacity_kg=200.0, cost_per_km=1.0)
    orders = [order(1, charge_kg=900), order(2)]
    r = client.post("/api/optimize", headers=headers, json={"orders": orders, "time_limit_s": 1})
    assert r.status_code == 200 and r.json()["dropped"] == ["CMD-001"]


def test_status_flow_and_proof(client_and_headers):
    client, headers, _ = client_and_headers
    add_vehicles(client, headers, count=1, capacity_kg=500.0, cost_per_km=1.0)
    orders = [order(1), order(2)]
    client.post("/api/orders", headers=headers, json=orders)
    client.post("/api/optimize", headers=headers, json={"orders": orders, "time_limit_s": 1})
    assert client.patch("/api/orders/CMD-001/status", headers=headers, json={"statut": "En route"}).status_code == 200
    assert client.patch("/api/orders/CMD-001/status", headers=headers, json={"statut": "Livré"}).status_code == 200
    client.post("/api/orders", headers=headers, json=[order(1), order(2), order(9)])
    assert client.patch("/api/orders/CMD-009/status", headers=headers, json={"statut": "En route"}).status_code == 200
    statuses = {o["id"]: o["statut"] for o in client.get("/api/orders", headers=headers).json()}
    assert statuses["CMD-001"] == "Livré" and statuses["CMD-009"] == "En route"
    proof = client.get("/api/proof", headers=headers).json()
    assert [p["commande"] for p in proof] == ["CMD-001"]


def test_delivered_order_is_final_and_unknown_order_404(client_and_headers):
    client, headers, _ = client_and_headers
    client.post("/api/orders", headers=headers, json=[order(1)])
    client.patch("/api/orders/CMD-001/status", headers=headers, json={"statut": "Livré"})
    r = client.patch("/api/orders/CMD-001/status", headers=headers, json={"statut": "En route"})
    assert r.status_code == 409 and "définitive" in r.json()["detail"]
    assert client.patch("/api/orders/NOPE/status", headers=headers, json={"statut": "Livré"}).status_code == 404


def test_driver_creation_with_vehicle_and_password_change(client_and_headers):
    client, headers, user = client_and_headers
    add_vehicles(client, headers, count=1, capacity_kg=500.0, cost_per_km=0.8)
    drv = client.post(
        "/api/users",
        headers=headers,
        json={
            "username": "driver@test.tn",
            "password": "DriverPassword1",
            "role": "livreur",
            "full_name": "Karim",
            "vehicle_id": "V-1",
        },
    )
    assert drv.status_code == 201
    assert drv.json()["vehicle_id"] == "V-1"
    # Un véhicule lié à un livreur ne peut pas être supprimé
    assert client.delete("/api/vehicles/V-1", headers=headers).status_code == 409
    # Changement de mot de passe
    chg = client.post(
        "/api/change-password",
        json={"user_id": user["id"], "old_password": "Password123", "new_password": "NewPassword123"},
    )
    assert chg.status_code == 200
    assert client.post("/api/login", json={"username": user["username"], "password": "NewPassword123"}).status_code == 200


def test_cors_allows_the_front(client_and_headers):
    client, _, _ = client_and_headers
    r = client.options("/api/orders", headers={"Origin": "http://localhost:3000",
                                               "Access-Control-Request-Method": "POST"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:3000"
