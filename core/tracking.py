"""Suivi des statuts de livraison avec historique horodaté (SQLite).

L'historique `status_events` sert de PREUVE DE LIVRAISON : chaque changement de statut
est enregistré avec l'heure. Les transitions interdites sont refusées par le code.

    en_attente -> planifiee -> en_route -> livree
                                        \\-> echec -> en_attente (replanification)
"""
from __future__ import annotations

import hashlib
import random
import secrets
import sqlite3
from datetime import date, datetime, time, timedelta
import hmac

import pandas as pd

from .evaluate import Plan
from .models import Instance
from pathlib import Path

DEFAULT_DB_PATH = str(Path(__file__).resolve().parent.parent / "data" /"deliveryflow.db")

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
CREATE TABLE IF NOT EXISTS clients (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS vehicles (
    id TEXT PRIMARY KEY, name TEXT, kind TEXT, capacity_kg REAL, cost_per_km REAL,
    driver_day_cost REAL, max_hours REAL);
CREATE TABLE IF NOT EXISTS transport_orders (
    order_id TEXT PRIMARY KEY, client_id INTEGER, address TEXT, lat REAL, lon REAL,
    weight_kg REAL, goods_type TEXT, tw_start INTEGER, tw_end INTEGER, service_min INTEGER,
    price_tnd REAL, status TEXT NOT NULL DEFAULT 'en_attente');
CREATE TABLE IF NOT EXISTS routes (
    id INTEGER PRIMARY KEY AUTOINCREMENT, plan_label TEXT, day TEXT, vehicle_id TEXT,
    distance_m INTEGER, duration_min INTEGER, cost_tnd REAL, revenue_tnd REAL);
CREATE TABLE IF NOT EXISTS route_stops (
    route_id INTEGER, seq INTEGER, order_id TEXT, eta_min INTEGER);
CREATE TABLE IF NOT EXISTS status_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, order_id TEXT, old_status TEXT, new_status TEXT,
    ts TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('societe', 'livreur')),
    vehicle_id TEXT,
    full_name TEXT NOT NULL);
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
    # ------------------------------------------------------------ utilisateurs & login
    def register_user(
        self,
        username: str,
        password: str,
        role: str = "societe",
        full_name: str = "",
        vehicle_id: str | None = None,
    ) -> dict:
        clean_username = username.strip().lower()
        clean_name = (full_name or clean_username).strip()
        if not clean_username or not password:
            raise ValueError("L'adresse / identifiant et le mot de passe sont obligatoires.")
        if role not in ("societe", "livreur"):
            raise ValueError("Rôle invalide.")

        existing = self.conn.execute(
            "SELECT id FROM users WHERE lower(username)=?",
            (clean_username,),
        ).fetchone()
        if existing is not None:
            raise ValueError("Un compte existe déjà avec cette adresse / cet identifiant.")

        pw_hash = hash_password(password)
        with self.conn:
            cur = self.conn.execute(
                "INSERT INTO users(username, password_hash, role, vehicle_id, full_name) "
                "VALUES (?,?,?,?,?)",
                (clean_username, pw_hash, role, vehicle_id, clean_name),
            )
            user_id = cur.lastrowid

        return {
            "id": user_id,
            "username": clean_username,
            "role": role,
            "vehicle_id": vehicle_id,
            "full_name": clean_name,
        }
    def reset_password(self, username: str, new_password: str) -> bool:
        clean = username.strip().lower()
        if not clean or not new_password:
            return False
        row = self.conn.execute(
            "SELECT id FROM users WHERE lower(username) = ?",
            (clean,),
        ).fetchone()
        if not row:
            return False
        pw_hash = hash_password(new_password)
        self.conn.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (pw_hash, row[0]),
        )
        self.conn.commit()
        return True
    def create_user(
        self,
        username: str,
        password: str,
        role: str,
        full_name: str,
        vehicle_id: str | None = None,
    ) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT OR IGNORE INTO users(username, password_hash, role, vehicle_id, full_name) "
                "VALUES (?,?,?,?,?)",
                (username.strip(), hash_password(password), role, vehicle_id, full_name.strip()),
            )

    def seed_default_users(self) -> None:
        self.create_user("manager", "admin123", "societe", "Responsable Logistique", None)
        self.create_user("livreur1", "driver123", "livreur", "Livreur — Véhicule 1", "1")
        self.create_user("livreur2", "driver123", "livreur", "Livreur — Véhicule 2", "2")

    def authenticate_user(self, username: str, password: str) -> dict | None:
        row = self.conn.execute(
            "SELECT id, username, password_hash, role, vehicle_id, full_name FROM users "
            "WHERE username=?",
            (username.strip(),),
        ).fetchone()
        if row is None or not verify_password(password, row["password_hash"]):
            return None
        return {
            "id": row["id"],
            "username": row["username"],
            "role": row["role"],
            "vehicle_id": row["vehicle_id"],
            "full_name": row["full_name"],
        }
    # ------------------------------------------------------------ flotte (véhicules)
    def seed_default_vehicles(self) -> None:
        """Véhicules 1 et 2 : ceux auxquels sont rattachés livreur1 et livreur2."""
        for vid in ("1", "2"):
            self.conn.execute(
                "INSERT OR IGNORE INTO vehicles VALUES (?,?,?,?,?,?,?)",
                (vid, f"Véhicule {vid}", "standard", 500.0, 0.85, 0.0, 8.0),
            )
        self.conn.commit()

    def list_vehicles(self) -> list[dict]:
        rows = self.conn.execute(
            "SELECT id, name, capacity_kg, cost_per_km, driver_day_cost, max_hours "
            "FROM vehicles ORDER BY id"
        ).fetchall()
        return [dict(r) for r in rows]

    def vehicle_exists(self, vehicle_id: str) -> bool:
        row = self.conn.execute("SELECT 1 FROM vehicles WHERE id=?", (vehicle_id,)).fetchone()
        return row is not None

    def add_vehicle(
        self,
        vid: str,
        name: str,
        capacity_kg: float,
        cost_per_km: float,
        driver_day_cost: float,
        max_hours: float,
    ) -> None:
        self.conn.execute(
            "INSERT INTO vehicles(id, name, kind, capacity_kg, cost_per_km, driver_day_cost, max_hours) "
            "VALUES (?,?,?,?,?,?,?)",
            (vid, name or vid, "standard", capacity_kg, cost_per_km, driver_day_cost, max_hours),
        )
        self.conn.commit()

    def update_vehicle(
        self,
        vid: str,
        name: str,
        capacity_kg: float,
        cost_per_km: float,
        driver_day_cost: float,
        max_hours: float,
    ) -> bool:
        """Modifie un véhicule. Retourne False si l'identifiant n'existe pas."""
        cur = self.conn.execute(
            "UPDATE vehicles SET name=?, capacity_kg=?, cost_per_km=?, driver_day_cost=?, "
            "max_hours=? WHERE id=?",
            (name or vid, capacity_kg, cost_per_km, driver_day_cost, max_hours, vid),
        )
        self.conn.commit()
        return cur.rowcount > 0

    def delete_vehicle(self, vid: str) -> bool:
        """Supprime un véhicule. Refuse (VehicleInUse) si un livreur lui est rattaché.
        Retourne False si l'identifiant n'existe pas."""
        linked = self.conn.execute("SELECT username FROM users WHERE vehicle_id=?", (vid,)).fetchall()
        if linked:
            names = ", ".join(r["username"] for r in linked)
            raise VehicleInUse(f"Le véhicule « {vid} » est rattaché au compte livreur : {names}.")
        cur = self.conn.execute("DELETE FROM vehicles WHERE id=?", (vid,))
        self.conn.commit()
        return cur.rowcount > 0

    # ------------------------------------------------------------ chargement
    def load_instance(self, inst: Instance) -> None:
        cur = self.conn.cursor()
        for v in inst.vehicles:
            cur.execute(
                "INSERT OR REPLACE INTO vehicles VALUES (?,?,?,?,?,?,?)",
                (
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
            cur.execute("INSERT OR IGNORE INTO clients(name) VALUES (?)", (o.client,))
            cid = cur.execute("SELECT id FROM clients WHERE name=?", (o.client,)).fetchone()[0]
            cur.execute(
                "INSERT OR REPLACE INTO transport_orders VALUES (?,?,?,?,?,?,?,?,?,?,?,'en_attente')",
                (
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
        self.conn.commit()

    def save_plan(self, plan: Plan, day: date) -> None:
        cur = self.conn.cursor()
        for r in plan.routes:
            if not r.order_ids:
                continue
            cur.execute(
                "INSERT INTO routes(plan_label, day, vehicle_id, distance_m, duration_min, "
                "cost_tnd, revenue_tnd) VALUES (?,?,?,?,?,?,?)",
                (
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
                    "INSERT INTO route_stops VALUES (?,?,?,?)",
                    (rid, k, s.order_id, s.arrival),
                )
        self.conn.commit()

    # ------------------------------------------------------------ statuts
    def status(self, order_id: str) -> str:
        row = self.conn.execute(
            "SELECT status FROM transport_orders WHERE order_id=?", (order_id,)
        ).fetchone()
        if row is None:
            raise UnknownOrder(order_id)
        return row["status"]

    def allowed_next(self, order_id: str) -> list[str]:
        return sorted(TRANSITIONS[self.status(order_id)])

    def transition(
        self,
        order_id: str,
        new_status: str,
        note: str = "",
        ts: datetime | None = None,
    ) -> None:
        old = self.status(order_id)
        if new_status not in STATUSES:
            raise InvalidTransition(f"Statut inconnu : {new_status}")
        if new_status not in TRANSITIONS[old]:
            raise InvalidTransition(f"Transition interdite : {old} → {new_status}")
        stamp = _fmt(ts or datetime.now())
        self.conn.execute(
            "UPDATE transport_orders SET status=? WHERE order_id=?", (new_status, order_id)
        )
        self.conn.execute(
            "INSERT INTO status_events(order_id, old_status, new_status, ts, note) "
            "VALUES (?,?,?,?,?)",
            (order_id, old, new_status, stamp, note),
        )
        self.conn.commit()

    def mark_planned(self, plan: Plan, ts: datetime | None = None) -> int:
        """Passe les commandes servies de 'en_attente' à 'planifiee'."""
        count = 0
        for r in plan.routes:
            for oid in r.order_ids:
                if self.status(oid) == "en_attente":
                    self.transition(
                        oid, "planifiee", f"plan « {plan.method} » / {r.vehicle_name}", ts
                    )
                    count += 1
        return count

    def simulate_execution(
        self, plan: Plan, day: date, fail_prob: float = 0.1, seed: int = 1
    ) -> dict:
        """Simule la journée : chaque arrêt passe en route puis livré ou échec (horodaté)."""
        rng = random.Random(seed)
        base = datetime.combine(day, time(0, 0))
        self.mark_planned(
            plan,
            base + timedelta(minutes=plan.routes[0].depart_min - 30) if plan.routes else None,
        )
        counts = {"livree": 0, "echec": 0}
        for r in plan.routes:
            prev_dep = r.depart_min
            for s in r.stops:
                if self.status(s.order_id) != "planifiee":
                    prev_dep = s.departure
                    continue
                self.transition(
                    s.order_id,
                    "en_route",
                    r.vehicle_name,
                    base + timedelta(minutes=prev_dep),
                )
                if rng.random() < fail_prob:
                    self.transition(
                        s.order_id,
                        "echec",
                        rng.choice(FAILURE_REASONS),
                        base + timedelta(minutes=s.service_start),
                    )
                    counts["echec"] += 1
                else:
                    self.transition(
                        s.order_id,
                        "livree",
                        r.vehicle_name,
                        base + timedelta(minutes=s.departure),
                    )
                    counts["livree"] += 1
                prev_dep = s.departure
        return counts

    # ------------------------------------------------------------ lecture
    def statuses(self) -> pd.DataFrame:
        q = (
            "SELECT o.order_id AS order_id, c.name AS client, o.address AS address, "
            "o.status AS status FROM transport_orders o JOIN clients c ON c.id=o.client_id "
            "ORDER BY o.order_id"
        )
        return pd.read_sql_query(q, self.conn)

    def counts(self) -> dict:
        out = {s: 0 for s in STATUSES}
        for row in self.conn.execute(
            "SELECT status, COUNT(*) n FROM transport_orders GROUP BY status"
        ):
            out[row["status"]] = row["n"]
        return out

    def history(self, order_id: str | None = None) -> pd.DataFrame:
        q = (
            "SELECT e.id, e.order_id, e.old_status, e.new_status, e.ts, e.note "
            "FROM status_events e"
        )
        params: tuple = ()
        if order_id is not None:
            q += " WHERE e.order_id=?"
            params = (order_id,)
        q += " ORDER BY e.ts, e.id"
        return pd.read_sql_query(q, self.conn, params=params)

    def delivery_proof(self) -> pd.DataFrame:
        """Preuve de livraison : commande, client, statut final et heure de livraison."""
        q = (
            "SELECT e.order_id AS commande, c.name AS client, e.ts AS livree_le, "
            "e.note AS vehicule FROM status_events e "
            "JOIN transport_orders o ON o.order_id=e.order_id "
            "JOIN clients c ON c.id=o.client_id WHERE e.new_status='livree' ORDER BY e.ts"
        )
        return pd.read_sql_query(q, self.conn)