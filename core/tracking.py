"""Suivi des statuts de livraison avec historique horodaté (SQLite).

L'historique `status_events` sert de PREUVE DE LIVRAISON : chaque changement de statut
est enregistré avec l'heure. Les transitions interdites sont refusées par le code.

    en_attente -> planifiee -> en_route -> livree
                                        \\-> echec -> en_attente (replanification)
"""
from __future__ import annotations

import hashlib
import hmac
import random
import secrets
import sqlite3
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pandas as pd

from .evaluate import Plan
from .models import Instance

DEFAULT_DB_PATH = str(Path(__file__).resolve().parent.parent / "data" / "deliveryflow.db")

STATUSES = ("en_attente", "planifiee", "en_route", "livree", "echec")
STATUS_LABELS = {
    "en_attente": "En attente",
    "planifiee": "Planifiée",
    "en_route": "En route",
    "livree": "Livrée",
    "echec": "Échec",
}
TRANSITIONS = {
    "en_attente": {"planifiee"},
    "planifiee": {"en_route", "en_attente"},
    "en_route": {"livree", "echec"},
    "echec": {"en_attente"},
    "livree": set(),
}
FAILURE_REASONS = ["client absent", "adresse introuvable", "réception refusée"]


class InvalidTransition(ValueError):
    """Changement de statut interdit."""


class UnknownOrder(KeyError):
    """Commande absente de la base."""


class VehicleInUse(ValueError):
    """Véhicule encore rattaché à un compte livreur : suppression refusée."""


SCHEMA = """
CREATE TABLE IF NOT EXISTS companies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    join_code TEXT UNIQUE NOT NULL,
    depot_lat REAL,
    depot_lon REAL
);
CREATE TABLE IF NOT EXISTS clients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    UNIQUE(company_id, name)
);
CREATE TABLE IF NOT EXISTS vehicles (
    company_id INTEGER NOT NULL,
    id TEXT NOT NULL,
    name TEXT,
    kind TEXT,
    capacity_kg REAL,
    cost_per_km REAL,
    driver_day_cost REAL,
    max_hours REAL,
    PRIMARY KEY (company_id, id)
);
CREATE TABLE IF NOT EXISTS transport_orders (
    company_id INTEGER NOT NULL,
    order_id TEXT NOT NULL,
    client_id INTEGER,
    address TEXT,
    lat REAL,
    lon REAL,
    weight_kg REAL,
    goods_type TEXT,
    tw_start INTEGER,
    tw_end INTEGER,
    service_min INTEGER,
    price_tnd REAL,
    status TEXT NOT NULL DEFAULT 'en_attente',
    PRIMARY KEY (company_id, order_id)
);
CREATE TABLE IF NOT EXISTS routes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL,
    plan_label TEXT,
    day TEXT,
    vehicle_id TEXT,
    distance_m INTEGER,
    duration_min INTEGER,
    cost_tnd REAL,
    revenue_tnd REAL
);
CREATE TABLE IF NOT EXISTS route_stops (
    route_id INTEGER,
    seq INTEGER,
    order_id TEXT,
    eta_min INTEGER
);
CREATE TABLE IF NOT EXISTS status_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL,
    order_id TEXT,
    old_status TEXT,
    new_status TEXT,
    ts TEXT,
    note TEXT
);
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('societe', 'livreur')),
    vehicle_id TEXT,
    full_name TEXT NOT NULL
);
"""


def _fmt(ts: datetime) -> str:
    return ts.strftime("%Y-%m-%d %H:%M:%S")


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"{salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt_hex, digest_hex = stored.split("$")
        again = hash_password(password, bytes.fromhex(salt_hex)).split("$")[1]
    except ValueError:
        return False
    return hmac.compare_digest(again, digest_hex)


class TrackingDB:
    def __init__(self, path: str = DEFAULT_DB_PATH) -> None:
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        cols = {r[1] for r in self.conn.execute("PRAGMA table_info(companies)").fetchall()}
        if "depot_lat" not in cols:
            self.conn.execute("ALTER TABLE companies ADD COLUMN depot_lat REAL")
        if "depot_lon" not in cols:
            self.conn.execute("ALTER TABLE companies ADD COLUMN depot_lon REAL")
        self.conn.commit()

    def ensure_default_company(self, name: str = "Société par défaut") -> int:
        row = self.conn.execute("SELECT id FROM companies ORDER BY id LIMIT 1").fetchone()
        if row is not None:
            return int(row["id"])
        join_code = secrets.token_hex(4).upper()
        with self.conn:
            cur = self.conn.execute(
                "INSERT INTO companies(name, join_code) VALUES (?,?)",
                (name, join_code),
            )
        return int(cur.lastrowid)

    def get_depot(self, company_id: int) -> dict:
        row = self.conn.execute(
            "SELECT depot_lat, depot_lon FROM companies WHERE id=?",
            (company_id,),
        ).fetchone()
        if row is None:
            return {"depot_lat": None, "depot_lon": None}
        return {"depot_lat": row["depot_lat"], "depot_lon": row["depot_lon"]}

    def save_depot(self, company_id: int, depot_lat: float, depot_lon: float) -> bool:
        with self.conn:
            cur = self.conn.execute(
                "UPDATE companies SET depot_lat=?, depot_lon=? WHERE id=?",
                (depot_lat, depot_lon, company_id),
            )
        return cur.rowcount > 0

    def get_latest_plan(self, company_id: int) -> list[dict]:
        """Retourne les tournées de la dernière optimisation enregistrée pour la société."""
        last_row = self.conn.execute(
            "SELECT day, plan_label FROM routes WHERE company_id=? ORDER BY id DESC LIMIT 1",
            (company_id,),
        ).fetchone()
        if last_row is None:
            return []

        route_rows = self.conn.execute(
            "SELECT r.id, r.vehicle_id, r.distance_m, r.duration_min, r.cost_tnd, r.revenue_tnd, "
            "COALESCE(v.capacity_kg, 0) AS capacity_kg "
            "FROM routes r "
            "LEFT JOIN vehicles v ON v.company_id = r.company_id AND v.id = r.vehicle_id "
            "WHERE r.company_id=? AND r.day=? AND r.plan_label=? "
            "ORDER BY r.id",
            (company_id, last_row["day"], last_row["plan_label"]),
        ).fetchall()

        out: list[dict] = []
        for r in route_rows:
            stops_rows = self.conn.execute(
                "SELECT rs.order_id, COALESCE(c.name, rs.order_id) AS client, "
                "COALESCE(o.lat, 0) AS lat, COALESCE(o.lon, 0) AS lon, "
                "COALESCE(o.weight_kg, 0) AS charge_kg "
                "FROM route_stops rs "
                "LEFT JOIN transport_orders o ON o.company_id=? AND o.order_id=rs.order_id "
                "LEFT JOIN clients c ON c.id=o.client_id AND c.company_id=o.company_id "
                "WHERE rs.route_id=? ORDER BY rs.seq",
                (company_id, r["id"]),
            ).fetchall()
            stops = [
                {
                    "id": s["order_id"],
                    "client": s["client"],
                    "lat": s["lat"],
                    "lon": s["lon"],
                    "charge_kg": s["charge_kg"],
                }
                for s in stops_rows
            ]
            load_kg = sum(s["charge_kg"] for s in stops)
            out.append(
                {
                    "vehicle_id": r["vehicle_id"],
                    "distance_km": round((r["distance_m"] or 0) / 1000, 2),
                    "load_kg": load_kg,
                    "capacity_kg": r["capacity_kg"],
                    "est_hours": round((r["duration_min"] or 0) / 60, 2),
                    "revenue_tnd": round(r["revenue_tnd"] or 0, 2),
                    "cost_tnd": round(r["cost_tnd"] or 0, 2),
                    "net_tnd": round((r["revenue_tnd"] or 0) - (r["cost_tnd"] or 0), 2),
                    "stops": stops,
                }
            )
        return out

    # ------------------------------------------------------------ utilisateurs & login
    def register_company(
        self,
        company_name: str,
        username: str,
        password: str,
        full_name: str = "",
    ) -> dict:
        name = company_name.strip()
        uname = username.strip().lower()
        if not name or not uname:
            raise ValueError("Le nom de la société et l'identifiant sont obligatoires.")
        if len(password) < 8:
            raise ValueError("Le mot de passe doit contenir au moins 8 caractères.")
        if self.conn.execute("SELECT 1 FROM users WHERE lower(username)=?", (uname,)).fetchone():
            raise ValueError("Un compte existe déjà avec cet identifiant.")
        if self.conn.execute("SELECT 1 FROM companies WHERE lower(name)=?", (name.lower(),)).fetchone():
            raise ValueError("Une société porte déjà ce nom.")

        join_code = secrets.token_hex(4).upper()
        shown = (full_name or uname).strip()
        with self.conn:
            cid = self.conn.execute(
                "INSERT INTO companies(name, join_code) VALUES (?,?)",
                (name, join_code),
            ).lastrowid
            uid = self.conn.execute(
                "INSERT INTO users(company_id, username, password_hash, role, vehicle_id, full_name) "
                "VALUES (?,?,?,?,NULL,?)",
                (cid, uname, hash_password(password), "societe", shown),
            ).lastrowid

        return {
            "id": uid,
            "company_id": cid,
            "username": uname,
            "role": "societe",
            "vehicle_id": None,
            "full_name": shown,
            "join_code": join_code,
        }

    def register_driver(
        self,
        join_code: str,
        username: str,
        password: str,
        full_name: str = "",
        vehicle_id: str | None = None,
    ) -> dict:
        code = join_code.strip().upper()
        uname = username.strip().lower()
        clean_vid = vehicle_id.strip() if vehicle_id and vehicle_id.strip() else None
        if not code or not uname:
            raise ValueError("Le code de société et l'identifiant sont obligatoires.")
        if len(password) < 8:
            raise ValueError("Le mot de passe doit contenir au moins 8 caractères.")

        company = self.conn.execute(
            "SELECT id FROM companies WHERE upper(join_code)=?",
            (code,),
        ).fetchone()
        if company is None:
            raise ValueError("Code de société invalide.")

        if self.conn.execute("SELECT 1 FROM users WHERE lower(username)=?", (uname,)).fetchone():
            raise ValueError("Un compte existe déjà avec cet identifiant.")

        cid = company["id"]
        if clean_vid is not None and not self.vehicle_exists(cid, clean_vid):
            raise ValueError(f"Le véhicule « {clean_vid} » n'existe pas dans cette société.")
        shown = (full_name or uname).strip()
        with self.conn:
            uid = self.conn.execute(
                "INSERT INTO users(company_id, username, password_hash, role, vehicle_id, full_name) "
                "VALUES (?,?,?,?,?,?)",
                (cid, uname, hash_password(password), "livreur", clean_vid, shown),
            ).lastrowid

        return {
            "id": uid,
            "company_id": cid,
            "username": uname,
            "role": "livreur",
            "vehicle_id": clean_vid,
            "full_name": shown,
        }

    def change_password(self, user_id: int, old_password: str, new_password: str) -> bool:
        if len(new_password) < 8:
            raise ValueError("Le nouveau mot de passe doit contenir au moins 8 caractères.")
        row = self.conn.execute(
            "SELECT id, password_hash FROM users WHERE id=?",
            (user_id,),
        ).fetchone()
        if row is None or not verify_password(old_password, row["password_hash"]):
            return False
        pw_hash = hash_password(new_password)
        with self.conn:
            self.conn.execute(
                "UPDATE users SET password_hash=? WHERE id=?",
                (pw_hash, user_id),
            )
        return True

    def create_user(
        self,
        company_id: int,
        username: str,
        password: str,
        role: str,
        full_name: str,
        vehicle_id: str | None = None,
    ) -> None:
        uname = username.strip().lower()
        if not uname or not password:
            raise ValueError("L'identifiant et le mot de passe sont obligatoires.")
        if len(password) < 8:
            raise ValueError("Le mot de passe doit contenir au moins 8 caractères.")
        if role not in ("societe", "livreur"):
            raise ValueError("Rôle invalide.")
        with self.conn:
            self.conn.execute(
                "INSERT OR IGNORE INTO users(company_id, username, password_hash, role, vehicle_id, full_name) "
                "VALUES (?,?,?,?,?,?)",
                (company_id, uname, hash_password(password), role, vehicle_id, full_name.strip() or uname),
            )

    def authenticate_user(self, username: str, password: str) -> dict | None:
        clean = username.strip().lower()
        row = self.conn.execute(
            "SELECT id, company_id, username, password_hash, role, vehicle_id, full_name "
            "FROM users WHERE lower(username)=?",
            (clean,),
        ).fetchone()
        if row is None or not verify_password(password, row["password_hash"]):
            return None
        return {
            "id": row["id"],
            "company_id": row["company_id"],
            "username": row["username"],
            "role": row["role"],
            "vehicle_id": row["vehicle_id"],
            "full_name": row["full_name"],
        }

    # ------------------------------------------------------------ flotte (véhicules)
    def list_vehicles(self, company_id: int) -> list[dict]:
        rows = self.conn.execute(
            "SELECT id, name, kind, capacity_kg, cost_per_km, driver_day_cost, max_hours "
            "FROM vehicles WHERE company_id=? ORDER BY id",
            (company_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    def vehicle_exists(self, company_id: int, vehicle_id: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM vehicles WHERE company_id=? AND id=?",
            (company_id, vehicle_id),
        ).fetchone()
        return row is not None

    def add_vehicle(
        self,
        company_id: int,
        vid: str,
        name: str,
        capacity_kg: float,
        cost_per_km: float,
        driver_day_cost: float,
        max_hours: float,
        kind: str = "standard",
    ) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO vehicles(company_id, id, name, kind, capacity_kg, cost_per_km, driver_day_cost, max_hours) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (company_id, vid, name or vid, kind, capacity_kg, cost_per_km, driver_day_cost, max_hours),
            )

    def update_vehicle(
        self,
        company_id: int,
        vid: str,
        name: str,
        capacity_kg: float,
        cost_per_km: float,
        driver_day_cost: float,
        max_hours: float,
        kind: str = "standard",
    ) -> bool:
        """Modifie un véhicule d'une société. Retourne False si l'identifiant n'existe pas."""
        with self.conn:
            cur = self.conn.execute(
                "UPDATE vehicles SET name=?, kind=?, capacity_kg=?, cost_per_km=?, driver_day_cost=?, "
                "max_hours=? WHERE company_id=? AND id=?",
                (name or vid, kind, capacity_kg, cost_per_km, driver_day_cost, max_hours, company_id, vid),
            )
        return cur.rowcount > 0

    def delete_vehicle(self, company_id: int, vid: str) -> bool:
        """Supprime un véhicule d'une société. Refuse (VehicleInUse) si un livreur de la société lui est rattaché.
        Retourne False si l'identifiant n'existe pas."""
        linked = self.conn.execute(
            "SELECT username FROM users WHERE company_id=? AND vehicle_id=?",
            (company_id, vid),
        ).fetchall()
        if linked:
            names = ", ".join(r["username"] for r in linked)
            raise VehicleInUse(f"Le véhicule « {vid} » est rattaché au compte livreur : {names}.")
        with self.conn:
            cur = self.conn.execute(
                "DELETE FROM vehicles WHERE company_id=? AND id=?",
                (company_id, vid),
            )
        return cur.rowcount > 0

    # ------------------------------------------------------------ chargement
    def load_instance(self, company_id: int, inst: Instance) -> None:
        with self.conn:
            cur = self.conn.cursor()
            for v in inst.vehicles:
                cur.execute(
                    "INSERT OR REPLACE INTO vehicles("
                    "company_id, id, name, kind, capacity_kg, cost_per_km, driver_day_cost, max_hours"
                    ") VALUES (?,?,?,?,?,?,?,?)",
                    (
                        company_id,
                        v.vehicle_id,
                        v.name,
                        v.kind,
                        v.capacity_kg,
                        v.cost_per_km,
                        v.driver_day_cost,
                        v.max_hours,
                    ),
                )
            for o in inst.orders:
                cur.execute(
                    "INSERT OR IGNORE INTO clients(company_id, name) VALUES (?,?)",
                    (company_id, o.client),
                )
                cid = cur.execute(
                    "SELECT id FROM clients WHERE company_id=? AND name=?",
                    (company_id, o.client),
                ).fetchone()[0]
                cur.execute(
                    "INSERT OR REPLACE INTO transport_orders("
                    "company_id, order_id, client_id, address, lat, lon, weight_kg, goods_type, "
                    "tw_start, tw_end, service_min, price_tnd, status"
                    ") VALUES (?,?,?,?,?,?,?,?,?,?,?,?,'en_attente')",
                    (
                        company_id,
                        o.order_id,
                        cid,
                        o.address,
                        o.lat,
                        o.lon,
                        o.weight_kg,
                        o.goods_type,
                        o.tw_start,
                        o.tw_end,
                        o.service_min,
                        o.price_tnd,
                    ),
                )

    def save_plan(self, company_id: int, plan: Plan, day: date) -> None:
        with self.conn:
            cur = self.conn.cursor()
            cur.execute(
                "DELETE FROM route_stops WHERE route_id IN (SELECT id FROM routes WHERE company_id=?)",
                (company_id,),
            )
            cur.execute("DELETE FROM routes WHERE company_id=?", (company_id,))
            for r in plan.routes:
                if not r.order_ids:
                    continue
                cur.execute(
                    "INSERT INTO routes(company_id, plan_label, day, vehicle_id, distance_m, duration_min, "
                    "cost_tnd, revenue_tnd) VALUES (?,?,?,?,?,?,?,?)",
                    (
                        company_id,
                        plan.method,
                        day.isoformat(),
                        r.vehicle_id,
                        r.distance_m,
                        r.span_min,
                        r.cost_tnd,
                        r.revenue_tnd,
                    ),
                )
                rid = cur.lastrowid
                for k, s in enumerate(r.stops, start=1):
                    cur.execute(
                        "INSERT INTO route_stops(route_id, seq, order_id, eta_min) VALUES (?,?,?,?)",
                        (rid, k, s.order_id, s.arrival),
                    )

    # ------------------------------------------------------------ statuts
    def status(self, company_id: int, order_id: str) -> str:
        row = self.conn.execute(
            "SELECT status FROM transport_orders WHERE company_id=? AND order_id=?",
            (company_id, order_id),
        ).fetchone()
        if row is None:
            raise UnknownOrder(order_id)
        return row["status"]

    def allowed_next(self, company_id: int, order_id: str) -> list[str]:
        return sorted(TRANSITIONS[self.status(company_id, order_id)])

    def transition(
        self,
        company_id: int,
        order_id: str,
        new_status: str,
        note: str = "",
        ts: datetime | None = None,
    ) -> None:
        old = self.status(company_id, order_id)
        if new_status not in STATUSES:
            raise InvalidTransition(f"Statut inconnu : {new_status}")
        if new_status not in TRANSITIONS[old]:
            raise InvalidTransition(f"Transition interdite : {old} → {new_status}")
        stamp = _fmt(ts or datetime.now())
        with self.conn:
            self.conn.execute(
                "UPDATE transport_orders SET status=? WHERE company_id=? AND order_id=?",
                (new_status, company_id, order_id),
            )
            self.conn.execute(
                "INSERT INTO status_events(company_id, order_id, old_status, new_status, ts, note) "
                "VALUES (?,?,?,?,?,?)",
                (company_id, order_id, old, new_status, stamp, note),
            )

    def mark_planned(self, company_id: int, plan: Plan, ts: datetime | None = None) -> int:
        """Passe les commandes servies de 'en_attente' à 'planifiee'."""
        count = 0
        for r in plan.routes:
            for oid in r.order_ids:
                if self.status(company_id, oid) == "en_attente":
                    self.transition(
                        company_id,
                        oid,
                        "planifiee",
                        f"plan « {plan.method} » / {r.vehicle_name}",
                        ts,
                    )
                    count += 1
        return count

    def simulate_execution(
        self, company_id: int, plan: Plan, day: date, fail_prob: float = 0.1, seed: int = 1
    ) -> dict:
        """Simule la journée : chaque arrêt passe en route puis livré ou échec (horodaté)."""
        rng = random.Random(seed)
        base = datetime.combine(day, time(0, 0))
        self.mark_planned(
            company_id,
            plan,
            base + timedelta(minutes=plan.routes[0].depart_min - 30) if plan.routes else None,
        )
        counts = {"livree": 0, "echec": 0}
        for r in plan.routes:
            prev_dep = r.depart_min
            for s in r.stops:
                if self.status(company_id, s.order_id) != "planifiee":
                    prev_dep = s.departure
                    continue
                self.transition(
                    company_id,
                    s.order_id,
                    "en_route",
                    r.vehicle_name,
                    base + timedelta(minutes=prev_dep),
                )
                if rng.random() < fail_prob:
                    self.transition(
                        company_id,
                        s.order_id,
                        "echec",
                        rng.choice(FAILURE_REASONS),
                        base + timedelta(minutes=s.service_start),
                    )
                    counts["echec"] += 1
                else:
                    self.transition(
                        company_id,
                        s.order_id,
                        "livree",
                        r.vehicle_name,
                        base + timedelta(minutes=s.departure),
                    )
                    counts["livree"] += 1
                prev_dep = s.departure
        return counts

    # ------------------------------------------------------------ lecture
    def statuses(self, company_id: int) -> pd.DataFrame:
        q = (
            "SELECT o.order_id AS order_id, c.name AS client, o.address AS address, "
            "o.status AS status FROM transport_orders o "
            "JOIN clients c ON c.id=o.client_id AND c.company_id=o.company_id "
            "WHERE o.company_id=? "
            "ORDER BY o.order_id"
        )
        return pd.read_sql_query(q, self.conn, params=(company_id,))

    def counts(self, company_id: int) -> dict:
        out = {s: 0 for s in STATUSES}
        for row in self.conn.execute(
            "SELECT status, COUNT(*) n FROM transport_orders WHERE company_id=? GROUP BY status",
            (company_id,),
        ):
            out[row["status"]] = row["n"]
        return out

    def history(self, company_id: int, order_id: str | None = None) -> pd.DataFrame:
        q = (
            "SELECT e.id, e.order_id, e.old_status, e.new_status, e.ts, e.note "
            "FROM status_events e WHERE e.company_id=?"
        )
        params: list = [company_id]
        if order_id is not None:
            q += " AND e.order_id=?"
            params.append(order_id)
        q += " ORDER BY e.ts, e.id"
        return pd.read_sql_query(q, self.conn, params=tuple(params))

    def delivery_proof(self, company_id: int) -> pd.DataFrame:
        """Preuve de livraison : commande, client, statut final et heure de livraison."""
        q = (
            "SELECT e.order_id AS commande, c.name AS client, e.ts AS livree_le, "
            "e.note AS vehicule FROM status_events e "
            "JOIN transport_orders o ON o.company_id=e.company_id AND o.order_id=e.order_id "
            "JOIN clients c ON c.id=o.client_id AND c.company_id=o.company_id "
            "WHERE e.company_id=? AND e.new_status='livree' "
            "ORDER BY e.ts"
        )
        return pd.read_sql_query(q, self.conn, params=(company_id,))