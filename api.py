"""API HTTP de DeliveryFlow (FastAPI) : relie le front Next.js au noyau Python (core/).

Contrat repris de `services/api-service.ts` du front :
    GET   /api/orders                 liste des commandes
    POST  /api/orders                 REMPLACE la liste des commandes
    PATCH /api/orders/{id}/status     change le statut (historique horodaté = preuve)
    POST  /api/optimize               calcule les tournées (OR-Tools)
    POST  /api/login                  authentification (rôles 'societe' / 'livreur')
    POST  /api/register               inscription d'un utilisateur
    POST  /api/users                  création d'un utilisateur (ex. compte livreur)
    POST  /api/reset-password         réinitialisation du mot de passe
    GET   /api/depot                  récupère le dépôt enregistré d'un utilisateur
    PUT   /api/depot                  enregistre le dépôt d'un utilisateur
    GET   /api/vehicles               liste des véhicules de la flotte
    POST  /api/vehicles               ajoute un véhicule (id, nom, capacité, coûts)
    PUT   /api/vehicles/{id}          modifie un véhicule
    DELETE /api/vehicles/{id}         supprime un véhicule (refusé si un livreur lui est rattaché)
Ajouts : GET /api/proof (preuves de livraison), GET /api/health.

Lancement :  uvicorn api:app --port 8000
"""
from __future__ import annotations

import os
from collections import deque
from datetime import date
from threading import Lock
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator

from core.kpi import summarize
from core.models import Depot, Instance, Order, Vehicle
from core.solver import solve
from core.tracking import DEFAULT_DB_PATH, STATUS_LABELS, TRANSITIONS, TrackingDB, VehicleInUse

Statut = Literal["En attente", "En route", "Livré", "Échec"]
Role = Literal["societe", "livreur"]
# Le front ne connaît pas « Planifiée » : elle s'affiche « En attente ».
TO_DB = {"En attente": "en_attente", "En route": "en_route", "Livré": "livree", "Échec": "echec"}
FROM_DB = {
    "en_attente": "En attente",
    "planifiee": "En attente",
    "en_route": "En route",
    "livree": "Livré",
    "echec": "Échec",
}


class OrderIn(BaseModel):
    id: str = Field(min_length=1)
    client: str = Field(min_length=1)
    zone: str = ""
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    charge_kg: float = Field(gt=0)
    revenu_tnd: float = Field(ge=0)
    statut: Statut = "En attente"

    @field_validator("id", "client")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("ne peut pas être vide")
        return v


class VehicleBase(BaseModel):
    name: str = Field(default="", max_length=60)
    capacity_kg: float = Field(gt=0)
    cost_per_km: float = Field(ge=0)
    driver_day_cost: float = Field(default=0, ge=0)
    max_hours: float = Field(default=8, gt=0, le=24)
    kind: Literal["standard", "frigorifique"] = "standard"


class VehicleIn(VehicleBase):
    id: str = Field(min_length=1, max_length=30)  # matricule ou code, ex. "123 TUN 4567"

    @field_validator("id")
    @classmethod
    def _strip_id(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("ne peut pas être vide")
        return v


class OptimizeIn(BaseModel):
    # La flotte (nombre, capacités, coûts) vient maintenant de la base : voir /api/vehicles.
    orders: list[OrderIn]
    depot_lat: float | None = Field(default=None, ge=-90, le=90)
    depot_lon: float | None = Field(default=None, ge=-180, le=180)
    time_limit_s: int = Field(default=3, ge=1, le=60)


class StatusIn(BaseModel):
    statut: Statut


class LoginIn(BaseModel):
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)


class ResetPasswordRequest(BaseModel):
    username: str = Field(min_length=1)
    new_password: str = Field(min_length=4)


class DepotIn(BaseModel):
    username: str = Field(min_length=1)
    depot_lat: float = Field(ge=-90, le=90)
    depot_lon: float = Field(ge=-180, le=180)


class CreateUserIn(BaseModel):
    username: str = Field(min_length=1)
    password: str = Field(min_length=4)
    role: Role
    full_name: str = Field(min_length=1)
    vehicle_id: str | None = None


class RegisterIn(BaseModel):
    username: str = Field(min_length=1)
    password: str = Field(min_length=4)
    full_name: str = ""
    role: Role = "societe"
    vehicle_id: str | None = None


def _path(current: str, target: str) -> list[str] | None:
    """Plus court chemin dans la machine à états (ex. en_attente -> planifiee -> en_route)."""
    if current == target:
        return []
    seen, queue = {current}, deque([(current, [])])
    while queue:
        state, path = queue.popleft()
        for nxt in sorted(TRANSITIONS[state]):
            if nxt in seen:
                continue
            if nxt == target:
                return path + [nxt]
            seen.add(nxt)
            queue.append((nxt, path + [nxt]))
    return None


def create_app(db_path: str | None = None) -> FastAPI:
    app = FastAPI(title="DeliveryFlow API", version="1.0")
    origins = os.environ.get("DELIVERYFLOW_CORS", "http://localhost:3000,http://127.0.0.1:3000")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in origins.split(",")],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    db = TrackingDB(db_path or os.environ.get("DELIVERYFLOW_DB", DEFAULT_DB_PATH))
    lock = Lock()
    app.state.db = db

    def upsert(o: OrderIn) -> None:
        c = db.conn
        c.execute("INSERT OR IGNORE INTO clients(name) VALUES (?)", (o.client,))
        cid = c.execute("SELECT id FROM clients WHERE name=?", (o.client,)).fetchone()[0]
        exists = c.execute("SELECT 1 FROM transport_orders WHERE order_id=?", (o.id,)).fetchone()
        if exists:
            c.execute(
                "UPDATE transport_orders SET client_id=?, address=?, lat=?, lon=?, "
                "weight_kg=?, price_tnd=? WHERE order_id=?",
                (cid, o.zone, o.lat, o.lon, o.charge_kg, o.revenu_tnd, o.id),
            )
        else:
            c.execute(
                "INSERT INTO transport_orders VALUES (?,?,?,?,?,?,?,?,?,?,?,'en_attente')",
                (
                    o.id,
                    cid,
                    o.zone,
                    o.lat,
                    o.lon,
                    o.charge_kg,
                    "standard",
                    480,
                    1080,
                    10,
                    o.revenu_tnd,
                ),
            )
        c.commit()

    def move_to(order_id: str, target: str, note: str) -> None:
        path = _path(db.status(order_id), target)
        if path is None:
            raise HTTPException(
                409,
                f"Changement impossible : {STATUS_LABELS[db.status(order_id)]} "
                f"→ {STATUS_LABELS[target]} (une commande livrée est définitive).",
            )
        for step in path:
            db.transition(order_id, step, note)

    def list_orders() -> list[dict]:
        rows = db.conn.execute(
            "SELECT o.order_id, c.name, o.address, o.lat, o.lon, o.weight_kg, o.price_tnd, o.status "
            "FROM transport_orders o JOIN clients c ON c.id=o.client_id ORDER BY o.rowid"
        ).fetchall()
        return [
            {
                "id": r[0],
                "client": r[1],
                "zone": r[2],
                "lat": r[3],
                "lon": r[4],
                "charge_kg": r[5],
                "revenu_tnd": r[6],
                "statut": FROM_DB[r[7]],
            }
            for r in rows
        ]

    @app.get("/api/health")
    def health():
        return {"status": "ok", "orders": len(list_orders())}

    @app.post("/api/login")
    def login(body: LoginIn):
        with lock:
            user = db.authenticate_user(body.username, body.password)
        if not user:
            raise HTTPException(401, "Identifiant ou mot de passe invalide.")
        return user

    @app.post("/api/register", status_code=201)
    def register(body: RegisterIn):
        if body.role == "livreur" and not body.vehicle_id:
            raise HTTPException(400, "Un compte livreur doit préciser un identifiant de véhicule.")
        if body.role == "livreur" and not db.vehicle_exists(body.vehicle_id.strip()):
            raise HTTPException(
                422, f"Le véhicule « {body.vehicle_id.strip()} » n'existe pas : ajoutez-le d'abord."
            )
        with lock:
            try:
                user = db.register_user(
                    username=body.username,
                    password=body.password,
                    role=body.role,
                    full_name=body.full_name,
                    vehicle_id=body.vehicle_id.strip() if body.vehicle_id else None,
                )
            except ValueError as exc:
                raise HTTPException(400, str(exc))
        return user

    @app.post("/api/users", status_code=201)
    def create_user(body: CreateUserIn):
        if body.role == "livreur" and not body.vehicle_id:
            raise HTTPException(400, "Un compte livreur doit préciser un identifiant de véhicule.")
        if body.role == "livreur" and not db.vehicle_exists(body.vehicle_id.strip()):
            raise HTTPException(
                422, f"Le véhicule « {body.vehicle_id.strip()} » n'existe pas : ajoutez-le d'abord."
            )
        with lock:
            try:
                user = db.register_user(
                    username=body.username,
                    password=body.password,
                    role=body.role,
                    full_name=body.full_name,
                    vehicle_id=body.vehicle_id.strip() if body.vehicle_id else None,
                )
            except ValueError as exc:
                raise HTTPException(400, str(exc))
        return {"status": "ok", "user": user, "username": user["username"], "role": user["role"]}

    @app.post("/api/reset-password")
    def reset_password_endpoint(payload: ResetPasswordRequest):
        clean_username = payload.username.strip()
        if not clean_username:
            raise HTTPException(400, "Identifiant requis.")
        with lock:
            reset_fn = getattr(db, "reset_password", None) or getattr(db, "reset_user_password", None)
            if reset_fn is None:
                raise HTTPException(
                    500,
                    "Méthode de réinitialisation absente dans TrackingDB.",
                )
            updated = bool(reset_fn(clean_username, payload.new_password))
        if not updated:
            raise HTTPException(404, "Identifiant introuvable.")
        return {"status": "ok", "message": "Mot de passe mis à jour."}

    @app.get("/api/depot")
    def get_depot(username: str):
        clean_username = username.strip()
        if not clean_username:
            raise HTTPException(400, "Identifiant requis.")
        get_fn = getattr(db, "get_user_depot", None)
        if get_fn is None:
            return {"depot_lat": None, "depot_lon": None}
        depot = get_fn(clean_username)
        if not depot:
            return {"depot_lat": None, "depot_lon": None}
        return depot

    @app.put("/api/depot")
    def save_depot(body: DepotIn):
        clean_username = body.username.strip()
        with lock:
            set_fn = getattr(db, "set_user_depot", None)
            if set_fn is None:
                raise HTTPException(500, "Méthode set_user_depot absente dans TrackingDB.")
            updated = bool(set_fn(clean_username, body.depot_lat, body.depot_lon))
        if not updated:
            raise HTTPException(404, "Utilisateur introuvable.")
        return {
            "status": "ok",
            "username": clean_username,
            "depot_lat": body.depot_lat,
            "depot_lon": body.depot_lon,
        }

    # ------------------------------------------------------------ flotte
    @app.get("/api/vehicles")
    def get_vehicles():
        return db.list_vehicles()

    @app.post("/api/vehicles", status_code=201)
    def add_vehicle(v: VehicleIn):
        with lock:
            if db.vehicle_exists(v.id):
                raise HTTPException(409, f"Le véhicule « {v.id} » existe déjà.")
            db.add_vehicle(
                v.id, v.name.strip(), v.capacity_kg, v.cost_per_km, v.driver_day_cost, v.max_hours
            )
        return {"id": v.id}

    @app.put("/api/vehicles/{vehicle_id}")
    def update_vehicle(vehicle_id: str, v: VehicleBase):
        with lock:
            ok = db.update_vehicle(
                vehicle_id, v.name.strip(), v.capacity_kg, v.cost_per_km, v.driver_day_cost,
                v.max_hours,
            )
        if not ok:
            raise HTTPException(404, f"Véhicule inconnu : {vehicle_id}")
        return {"id": vehicle_id}

    @app.delete("/api/vehicles/{vehicle_id}")
    def delete_vehicle(vehicle_id: str):
        with lock:
            try:
                ok = db.delete_vehicle(vehicle_id)
            except VehicleInUse as e:
                raise HTTPException(409, str(e))
        if not ok:
            raise HTTPException(404, f"Véhicule inconnu : {vehicle_id}")
        return {"deleted": vehicle_id}

    @app.get("/api/orders")
    def get_orders():
        return list_orders()

    @app.post("/api/orders")
    def save_orders(orders: list[OrderIn]):
        ids = [o.id for o in orders]
        dup = sorted({i for i in ids if ids.count(i) > 1})
        if dup:
            raise HTTPException(422, f"Références en double : {', '.join(dup)}")
        with lock:
            keep = set(ids)
            for (oid,) in db.conn.execute("SELECT order_id FROM transport_orders").fetchall():
                if oid not in keep:
                    db.conn.execute("DELETE FROM transport_orders WHERE order_id=?", (oid,))
            db.conn.commit()
            for o in orders:
                new = not db.conn.execute(
                    "SELECT 1 FROM transport_orders WHERE order_id=?", (o.id,)
                ).fetchone()
                upsert(o)
                # statut fourni à l'import : seulement pour une nouvelle commande
                if new and o.statut != "En attente":
                    move_to(o.id, TO_DB[o.statut], "import")
        return {"saved": len(orders)}

    @app.patch("/api/orders/{order_id}/status")
    def set_status(order_id: str, body: StatusIn):
        with lock:
            try:
                db.status(order_id)
            except KeyError:
                raise HTTPException(404, f"Commande inconnue : {order_id}")
            if FROM_DB[db.status(order_id)] == body.statut and body.statut != "En attente":
                return {"id": order_id, "statut": body.statut}
            move_to(order_id, TO_DB[body.statut], "API")
            return {"id": order_id, "statut": FROM_DB[db.status(order_id)]}

    @app.get("/api/proof")
    def proof():
        return db.delivery_proof().to_dict(orient="records")

    @app.post("/api/optimize")
    def optimize(req: OptimizeIn):
        pending = [o for o in req.orders if o.statut == "En attente"]
        if not pending:
            raise HTTPException(422, "Aucune commande « En attente » à planifier.")
        ids = [o.id for o in pending]
        if len(set(ids)) != len(ids):
            raise HTTPException(422, "Références de commande en double.")
        fleet = db.list_vehicles()
        if not fleet:
            raise HTTPException(422, "Ajoutez au moins un véhicule avant d'optimiser.")
        max_cap = max(v["capacity_kg"] for v in fleet)
        warnings: list[str] = []
        if req.depot_lat is not None and req.depot_lon is not None:
            depot = Depot("Dépôt", req.depot_lat, req.depot_lon)
        elif os.environ.get("DELIVERYFLOW_DEPOT"):
            lat, lon = (float(x) for x in os.environ["DELIVERYFLOW_DEPOT"].split(","))
            depot = Depot("Dépôt", lat, lon)
        else:
            lat = sum(o.lat for o in pending) / len(pending)
            lon = sum(o.lon for o in pending) / len(pending)
            depot = Depot("Dépôt (centre des livraisons)", lat, lon)
            warnings.append(
                "Adresse du dépôt non fournie : le centre des livraisons est utilisé "
                "comme point de départ (définir DELIVERYFLOW_DEPOT=lat,lon)."
            )
        heavy = [o.id for o in pending if o.charge_kg > max_cap]
        if heavy:
            warnings.append(
                f"Commande(s) plus lourde(s) que la capacité d'un véhicule, non servie(s) : "
                f"{', '.join(heavy)}."
            )
        inst = Instance(
            depot=depot,
            orders=[
                Order(o.id, o.client, o.zone, o.lat, o.lon, o.charge_kg, price_tnd=o.revenu_tnd)
                for o in pending
            ],
            vehicles=[
                Vehicle(
                    v["id"], v["name"], "standard", v["capacity_kg"], v["cost_per_km"],
                    v["driver_day_cost"], v["max_hours"],
                )
                for v in fleet
            ],
        )
        plan = solve(inst, time_limit_s=req.time_limit_s)
        with lock:
            for o in pending:
                upsert(o)
            plan_ids = {oid for r in plan.routes for oid in r.order_ids}
            for oid in plan_ids:
                if db.status(oid) == "en_attente":
                    db.transition(oid, "planifiee", "optimisation")
            db.save_plan(plan, date.today())
        used = [r for r in plan.routes if r.order_ids]
        routes = [
            {
                "vehicle_id": r.vehicle_id,
                "distance_km": round(r.km, 2),
                "load_kg": r.load_kg,
                "capacity_kg": r.capacity_kg,
                "est_hours": round(r.span_min / 60, 2),
                "revenue_tnd": round(r.revenue_tnd, 2),
                "cost_tnd": round(r.cost_tnd, 2),
                "net_tnd": round(r.profit_tnd, 2),
                "stops": [
                    {
                        "id": s.order_id,
                        "client": inst.order(s.order_id).client,
                        "lat": inst.order(s.order_id).lat,
                        "lon": inst.order(s.order_id).lon,
                        "charge_kg": inst.order(s.order_id).weight_kg,
                    }
                    for s in r.stops
                ],
            }
            for r in used
        ]
        k = summarize(plan, inst)
        return {
            "status": "OK",
            "summary": {
                "vehicles_used": k["vehicles_used"],
                "total_distance_km": round(k["km"], 2),
                "total_revenue_tnd": round(k["revenue_tnd"], 2),
                "total_net_tnd": round(k["profit_tnd"], 2),
            },
            "routes": routes,
            "dropped": list(plan.dropped),
            "warnings": warnings,
        }

    return app


app = create_app()