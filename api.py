"""API HTTP de DeliveryFlow (FastAPI) : relie le front Next.js au noyau Python (core/).

Lancement :  uvicorn api:app --reload --host 127.0.0.1 --port 8000
"""
from __future__ import annotations

import os
from collections import deque
from datetime import date
from threading import Lock
from typing import Literal

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator

from core.kpi import summarize
from core.models import Depot, Instance, Order, Vehicle
from core.solver import solve
from core.tracking import DEFAULT_DB_PATH, STATUS_LABELS, TRANSITIONS, TrackingDB, VehicleInUse

Statut = Literal["En attente", "En route", "Livré", "Échec"]
Role = Literal["societe", "livreur"]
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
    id: str = Field(min_length=1, max_length=30)

    @field_validator("id")
    @classmethod
    def _strip_id(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("ne peut pas être vide")
        return v


class OptimizeIn(BaseModel):
    orders: list[OrderIn]
    depot_lat: float | None = Field(default=None, ge=-90, le=90)
    depot_lon: float | None = Field(default=None, ge=-180, le=180)
    time_limit_s: int = Field(default=3, ge=1, le=60)
    company_id: int | None = None


class StatusIn(BaseModel):
    statut: Statut


class LoginIn(BaseModel):
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)


class ChangePasswordIn(BaseModel):
    user_id: int = Field(gt=0)
    old_password: str = Field(min_length=1)
    new_password: str = Field(min_length=8)


class DepotIn(BaseModel):
    username: str = ""
    depot_lat: float = Field(ge=-90, le=90)
    depot_lon: float = Field(ge=-180, le=180)
    company_id: int | None = None


class RegisterCompanyIn(BaseModel):
    company_name: str = Field(min_length=1)
    username: str = Field(min_length=1)
    password: str = Field(min_length=8)
    full_name: str = ""


class RegisterDriverIn(BaseModel):
    join_code: str = Field(min_length=1)
    username: str = Field(min_length=1)
    password: str = Field(min_length=8)
    full_name: str = ""


class CreateUserIn(BaseModel):
    username: str = Field(min_length=1)
    password: str = Field(default="Driver1234", min_length=8)
    full_name: str = ""
    role: Role = "livreur"
    join_code: str = ""
    vehicle_id: str | None = None


class RegisterIn(BaseModel):
    username: str = Field(min_length=1)
    password: str = Field(min_length=8)
    full_name: str = ""
    role: Role = "societe"
    company_name: str = ""
    join_code: str = ""
    vehicle_id: str | None = None


def _path(current: str, target: str) -> list[str] | None:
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


def _resolve_company_id(header_cid: int | None, body_cid: int | None = None) -> int:
    cid = header_cid if header_cid is not None else body_cid
    if cid is None or cid <= 0:
        raise HTTPException(400, "Identifiant de société (company_id) requis.")
    return cid


def create_app(db_path: str | None = None) -> FastAPI:
    app = FastAPI(title="DeliveryFlow API", version="1.1")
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

    def upsert_order(company_id: int, o: OrderIn) -> None:
        c = db.conn
        c.execute(
            "INSERT OR IGNORE INTO clients(company_id, name) VALUES (?,?)",
            (company_id, o.client),
        )
        cid = c.execute(
            "SELECT id FROM clients WHERE company_id=? AND name=?",
            (company_id, o.client),
        ).fetchone()[0]
        exists = c.execute(
            "SELECT 1 FROM transport_orders WHERE company_id=? AND order_id=?",
            (company_id, o.id),
        ).fetchone()
        if exists:
            c.execute(
                "UPDATE transport_orders SET client_id=?, address=?, lat=?, lon=?, "
                "weight_kg=?, price_tnd=? WHERE company_id=? AND order_id=?",
                (cid, o.zone, o.lat, o.lon, o.charge_kg, o.revenu_tnd, company_id, o.id),
            )
        else:
            c.execute(
                "INSERT INTO transport_orders("
                "company_id, order_id, client_id, address, lat, lon, weight_kg, goods_type, "
                "tw_start, tw_end, service_min, price_tnd, status"
                ") VALUES (?,?,?,?,?,?,?,?,?,?,?,?,'en_attente')",
                (
                    company_id,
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

    def move_to(company_id: int, order_id: str, target: str, note: str) -> None:
        path = _path(db.status(company_id, order_id), target)
        if path is None:
            raise HTTPException(
                409,
                f"Changement impossible : {STATUS_LABELS[db.status(company_id, order_id)]} "
                f"→ {STATUS_LABELS[target]} (une commande livrée est définitive).",
            )
        for step in path:
            db.transition(company_id, order_id, step, note)

    def list_orders(company_id: int) -> list[dict]:
        rows = db.conn.execute(
            "SELECT o.order_id, c.name, o.address, o.lat, o.lon, o.weight_kg, o.price_tnd, o.status "
            "FROM transport_orders o "
            "JOIN clients c ON c.id=o.client_id AND c.company_id=o.company_id "
            "WHERE o.company_id=? ORDER BY o.rowid",
            (company_id,),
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
    def health(x_company_id: int | None = Header(default=None)):
        count = len(list_orders(x_company_id)) if x_company_id else 0
        return {"status": "ok", "orders": count}

    @app.post("/api/login")
    def login(body: LoginIn):
        with lock:
            user = db.authenticate_user(body.username, body.password)
        if not user:
            raise HTTPException(401, "Identifiant ou mot de passe invalide.")
        return user

    @app.post("/api/register/company", status_code=201)
    def register_company_endpoint(body: RegisterCompanyIn):
        with lock:
            try:
                return db.register_company(
                    company_name=body.company_name,
                    username=body.username,
                    password=body.password,
                    full_name=body.full_name,
                )
            except ValueError as exc:
                raise HTTPException(400, str(exc))

    @app.post("/api/register/driver", status_code=201)
    def register_driver_endpoint(body: RegisterDriverIn):
        with lock:
            try:
                return db.register_driver(
                    join_code=body.join_code,
                    username=body.username,
                    password=body.password,
                    full_name=body.full_name,
                )
            except ValueError as exc:
                raise HTTPException(400, str(exc))

    @app.post("/api/register", status_code=201)
    def register(body: RegisterIn):
        with lock:
            try:
                if body.role == "livreur":
                    return db.register_driver(
                        join_code=body.join_code,
                        username=body.username,
                        password=body.password,
                        full_name=body.full_name,
                        vehicle_id=body.vehicle_id,
                    )
                company_title = body.company_name.strip() or body.full_name.strip() or body.username.strip()
                return db.register_company(
                    company_name=company_title,
                    username=body.username,
                    password=body.password,
                    full_name=body.full_name,
                )
            except ValueError as exc:
                raise HTTPException(400, str(exc))

    @app.post("/api/users", status_code=201)
    def create_user(body: CreateUserIn, x_company_id: int | None = Header(default=None)):
        cid = _resolve_company_id(x_company_id)
        with lock:
            join_code = body.join_code.strip()
            if not join_code and hasattr(db, "conn"):
                try:
                    row = db.conn.execute(
                        "SELECT join_code FROM companies WHERE id=?",
                        (cid,),
                    ).fetchone()
                    if row and row[0]:
                        join_code = row[0]
                except Exception:
                    join_code = ""
            try:
                return db.register_driver(
                    join_code=join_code,
                    username=body.username,
                    password=body.password,
                    full_name=body.full_name,
                    vehicle_id=body.vehicle_id,
                )
            except ValueError as exc:
                raise HTTPException(400, str(exc))

    @app.post("/api/change-password")
    def change_password_endpoint(body: ChangePasswordIn):
        with lock:
            try:
                ok = db.change_password(body.user_id, body.old_password, body.new_password)
            except ValueError as exc:
                raise HTTPException(400, str(exc))
        if not ok:
            raise HTTPException(401, "Ancien mot de passe invalide ou utilisateur introuvable.")
        return {"status": "ok", "message": "Mot de passe mis à jour."}

    @app.get("/api/depot")
    def get_depot(
        username: str | None = Query(default=None),
        x_company_id: int | None = Header(default=None),
    ):
        cid = _resolve_company_id(x_company_id)
        get_fn = getattr(db, "get_depot", None) or getattr(db, "get_user_depot", None)
        if callable(get_fn):
            try:
                res = get_fn(cid, username) if username else get_fn(cid)
                if res:
                    return res
            except TypeError:
                if username:
                    res = get_fn(username.strip())
                    if res:
                        return res
        return {"depot_lat": None, "depot_lon": None}

    @app.put("/api/depot")
    def save_depot(
        body: DepotIn,
        x_company_id: int | None = Header(default=None),
    ):
        cid = _resolve_company_id(x_company_id, body.company_id)
        with lock:
            ok = db.save_depot(cid, body.depot_lat, body.depot_lon)
        if not ok:
            raise HTTPException(404, f"Société introuvable : {cid}")
        return {
            "status": "ok",
            "company_id": cid,
            "username": body.username.strip().lower(),
            "depot_lat": body.depot_lat,
            "depot_lon": body.depot_lon,
        }

    # ------------------------------------------------------------ flotte
    @app.get("/api/vehicles")
    def get_vehicles(x_company_id: int | None = Header(default=None)):
        cid = _resolve_company_id(x_company_id)
        return db.list_vehicles(cid)

    @app.post("/api/vehicles", status_code=201)
    def add_vehicle(v: VehicleIn, x_company_id: int | None = Header(default=None)):
        cid = _resolve_company_id(x_company_id)
        with lock:
            if db.vehicle_exists(cid, v.id):
                raise HTTPException(409, f"Le véhicule « {v.id} » existe déjà.")
            db.add_vehicle(
                cid, v.id, v.name.strip(), v.capacity_kg, v.cost_per_km, v.driver_day_cost,
                v.max_hours, v.kind,
            )
        return {"id": v.id}

    @app.put("/api/vehicles/{vehicle_id}")
    def update_vehicle(
        vehicle_id: str,
        v: VehicleBase,
        x_company_id: int | None = Header(default=None),
    ):
        cid = _resolve_company_id(x_company_id)
        with lock:
            ok = db.update_vehicle(
                cid, vehicle_id, v.name.strip(), v.capacity_kg, v.cost_per_km, v.driver_day_cost,
                v.max_hours, v.kind,
            )
        if not ok:
            raise HTTPException(404, f"Véhicule inconnu : {vehicle_id}")
        return {"id": vehicle_id}

    @app.delete("/api/vehicles/{vehicle_id}")
    def delete_vehicle(vehicle_id: str, x_company_id: int | None = Header(default=None)):
        cid = _resolve_company_id(x_company_id)
        with lock:
            try:
                ok = db.delete_vehicle(cid, vehicle_id)
            except VehicleInUse as e:
                raise HTTPException(409, str(e))
        if not ok:
            raise HTTPException(404, f"Véhicule inconnu : {vehicle_id}")
        return {"deleted": vehicle_id}

    @app.get("/api/orders")
    def get_orders(x_company_id: int | None = Header(default=None)):
        cid = _resolve_company_id(x_company_id)
        return list_orders(cid)

    @app.get("/api/routes")
    def getRoutes(x_company_id: int | None = Header(default=None)):
        cid = _resolve_company_id(x_company_id)
        return db.get_latest_plan(cid)
    @app.post("/api/orders")
    def save_orders(orders: list[OrderIn], x_company_id: int | None = Header(default=None)):
        cid = _resolve_company_id(x_company_id)
        ids = [o.id for o in orders]
        dup = sorted({i for i in ids if ids.count(i) > 1})
        if dup:
            raise HTTPException(422, f"Références en double : {', '.join(dup)}")
        with lock:
            keep = set(ids)
            for (oid,) in db.conn.execute(
                "SELECT order_id FROM transport_orders WHERE company_id=?",
                (cid,),
            ).fetchall():
                if oid not in keep:
                    db.conn.execute(
                        "DELETE FROM transport_orders WHERE company_id=? AND order_id=?",
                        (cid, oid),
                    )
            db.conn.commit()
            for o in orders:
                new = not db.conn.execute(
                    "SELECT 1 FROM transport_orders WHERE company_id=? AND order_id=?",
                    (cid, o.id),
                ).fetchone()
                upsert_order(cid, o)
                if new and o.statut != "En attente":
                    move_to(cid, o.id, TO_DB[o.statut], "import")
        return {"saved": len(orders)}

    @app.patch("/api/orders/{order_id}/status")
    def set_status(
        order_id: str,
        body: StatusIn,
        x_company_id: int | None = Header(default=None),
    ):
        cid = _resolve_company_id(x_company_id)
        with lock:
            try:
                db.status(cid, order_id)
            except KeyError:
                raise HTTPException(404, f"Commande inconnue : {order_id}")
            if FROM_DB[db.status(cid, order_id)] == body.statut and body.statut != "En attente":
                return {"id": order_id, "statut": body.statut}
            move_to(cid, order_id, TO_DB[body.statut], "API")
            return {"id": order_id, "statut": FROM_DB[db.status(cid, order_id)]}

    @app.get("/api/proof")
    def proof(x_company_id: int | None = Header(default=None)):
        cid = _resolve_company_id(x_company_id)
        return db.delivery_proof(cid).to_dict(orient="records")

    @app.post("/api/optimize")
    def optimize(req: OptimizeIn, x_company_id: int | None = Header(default=None)):
        cid = _resolve_company_id(x_company_id, req.company_id)
        pending = [o for o in req.orders if o.statut == "En attente"]
        if not pending:
            raise HTTPException(422, "Aucune commande « En attente » à planifier.")
        ids = [o.id for o in pending]
        if len(set(ids)) != len(ids):
            raise HTTPException(422, "Références de commande en double.")
        fleet = db.list_vehicles(cid)
        if not fleet:
            raise HTTPException(422, "Ajoutez au moins un véhicule avant d'optimiser.")
        max_cap = max(v["capacity_kg"] for v in fleet)
        warnings: list[str] = []
        saved_depot = db.get_depot(cid)
        if req.depot_lat is not None and req.depot_lon is not None:
            depot = Depot("Dépôt", req.depot_lat, req.depot_lon)
        elif saved_depot["depot_lat"] is not None and saved_depot["depot_lon"] is not None:
            depot = Depot("Dépôt", saved_depot["depot_lat"], saved_depot["depot_lon"])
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
                    v["id"], v["name"], v.get("kind", "standard"), v["capacity_kg"],
                    v["cost_per_km"], v["driver_day_cost"], v["max_hours"],
                )
                for v in fleet
            ],
        )
        plan = solve(inst, time_limit_s=req.time_limit_s)
        with lock:
            for o in pending:
                upsert_order(cid, o)
            plan_ids = {oid for r in plan.routes for oid in r.order_ids}
            for oid in plan_ids:
                if db.status(cid, oid) == "en_attente":
                    db.transition(cid, oid, "planifiee", "optimisation")
            db.save_plan(cid, plan, date.today())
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