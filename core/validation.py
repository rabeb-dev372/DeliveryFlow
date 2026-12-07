"""Lecture et validation des fichiers d'entrée (CSV ou Excel fournis par le responsable).

Principe : ne jamais planter sur un fichier mal formé. Chaque problème devient un
message lisible « Ligne 7 : latitude manquante », la ligne fautive est ignorée et les
lignes valides sont conservées.
"""
from __future__ import annotations

import csv
import io
import math
from dataclasses import dataclass, field

import pandas as pd

from .models import GOODS_TYPES, VEHICLE_KINDS, Order, Vehicle, hhmm, parse_hhmm

# (lat_min, lat_max, lon_min, lon_max) : large boîte englobant la Tunisie
TUNISIA_BBOX = (30.0, 38.0, 7.0, 12.0)

# order_id est facultatif (généré si la colonne est absente)
REQUIRED_ORDER_COLS = ["client", "address", "lat", "lon", "weight_kg"]
# seuls le type et la capacité sont indispensables ; le reste a une valeur par défaut signalée
REQUIRED_VEHICLE_COLS = ["kind", "capacity_kg"]
VEHICLE_DEFAULTS = {"cost_per_km": 0.5, "driver_day_cost": 0.0, "max_hours": 8.0}

ALIASES = {
    "id": "order_id", "commande": "order_id", "ordre": "order_id", "n°": "order_id",
    "numero": "order_id", "numéro": "order_id",
    "adresse": "address", "adresse_livraison": "address",
    "latitude": "lat", "longitude": "lon", "lng": "lon",
    "poids": "weight_kg", "poids_kg": "weight_kg", "weight": "weight_kg",
    "type_marchandise": "goods_type", "marchandise": "goods_type",
    "debut": "tw_start", "début": "tw_start", "fin": "tw_end",
    "service": "service_min", "prix": "price_tnd", "prix_tnd": "price_tnd",
}
VEHICLE_ALIASES = {
    "id": "vehicle_id", "immatriculation": "vehicle_id", "matricule": "vehicle_id",
    "nom": "name", "vehicule": "name", "véhicule": "name",
    "type": "kind", "capacite": "capacity_kg", "capacité": "capacity_kg",
    "capacite_kg": "capacity_kg", "capacité_kg": "capacity_kg", "charge_max_kg": "capacity_kg",
    "cout_km": "cost_per_km", "coût_km": "cost_per_km", "cout_par_km": "cost_per_km",
    "coût_par_km": "cost_per_km", "cout_chauffeur": "driver_day_cost",
    "coût_chauffeur": "driver_day_cost", "cout_chauffeur_jour": "driver_day_cost",
    "heures_max": "max_hours", "duree_max_h": "max_hours", "durée_max_h": "max_hours",
}

GOODS_ALIASES = {"standard": "standard", "sec": "standard", "frais": "frais",
                 "froid": "frais", "frigorifique": "frais", "refrigere": "frais",
                 "réfrigéré": "frais"}
KIND_ALIASES = {"standard": "standard", "frigorifique": "frigorifique",
                "frigo": "frigorifique", "froid": "frigorifique"}

EXCEL_EXTENSIONS = (".xlsx", ".xlsm")


@dataclass
class ParseResult:
    orders: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


# ---------------------------------------------------------------- utilitaires
def _clean(v):
    """None / NaN / chaîne vide -> None ; sinon valeur nettoyée."""
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    if isinstance(v, str):
        v = v.strip()
        return v if v else None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    return v


def _num(v):
    """Retourne (valeur, état) avec état in {'ok', 'missing', 'invalid'}."""
    v = _clean(v)
    if v is None:
        return None, "missing"
    if isinstance(v, str):
        v = v.replace(",", ".").replace(" ", "")
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None, "invalid"
    if math.isnan(x) or math.isinf(x):
        return None, "invalid"
    return x, "ok"


def _rename(df: pd.DataFrame, aliases: dict) -> pd.DataFrame:
    def norm(c):
        c = str(c).strip().lower().replace(" ", "_")
        return aliases.get(c, c)
    return df.rename(columns=norm)


def _normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    return _rename(df, ALIASES)


def normalize_order_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Noms de colonnes canoniques (accepte des en-têtes en français)."""
    return _rename(df, ALIASES)


def normalize_vehicle_columns(df: pd.DataFrame) -> pd.DataFrame:
    return _rename(df, VEHICLE_ALIASES)


# ---------------------------------------------------------------- lecture de fichiers
def _read_bytes(source) -> bytes:
    if isinstance(source, (bytes, bytearray)):
        return bytes(source)
    if hasattr(source, "read"):
        raw = source.read()
        return raw if isinstance(raw, bytes) else str(raw).encode("utf-8")
    with open(source, "rb") as fh:
        return fh.read()


def _read_csv_bytes(raw: bytes) -> tuple[pd.DataFrame | None, list[str]]:
    errors: list[str] = []
    if not raw.strip():
        return None, ["Le fichier est vide."]
    text = None
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            if enc != "utf-8-sig":
                errors.append(f"Encodage non UTF-8 détecté : lecture en {enc} "
                              "(vérifiez les accents).")
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        return None, ["Encodage du fichier illisible."]
    try:
        df = pd.read_csv(io.StringIO(text), sep=None, engine="python", dtype=str,
                         keep_default_na=False)
    except (pd.errors.ParserError, pd.errors.EmptyDataError, ValueError, csv.Error) as exc:
        return None, errors + [f"CSV mal formé : {exc}"]
    if df.empty:
        return None, errors + ["Le CSV ne contient aucune ligne de données."]
    return df, errors


def _read_excel_bytes(raw: bytes) -> tuple[pd.DataFrame | None, list[str]]:
    try:
        df = pd.read_excel(io.BytesIO(raw), dtype=str, engine="openpyxl")
    except ImportError:
        return None, ["Lecture Excel impossible : installez openpyxl (pip install openpyxl)."]
    except Exception as exc:  # fichier corrompu, ancien format .xls, mot de passe…
        return None, [f"Fichier Excel illisible ({exc}). Enregistrez-le au format .xlsx ou CSV."]
    df = df.fillna("")
    if df.empty:
        return None, ["La première feuille ne contient aucune ligne de données."]
    return df, []


def read_csv_safely(source) -> tuple[pd.DataFrame | None, list[str]]:
    """Lit un CSV (bytes, chemin ou fichier) en détectant séparateur et encodage."""
    try:
        raw = _read_bytes(source)
    except OSError as exc:
        return None, [f"Fichier illisible : {exc}"]
    return _read_csv_bytes(raw)


def read_table_safely(source, filename: str | None = None) -> tuple[pd.DataFrame | None, list[str]]:
    """Lit un CSV ou un Excel (.xlsx) fourni par le responsable. Ne lève jamais d'exception."""
    try:
        raw = _read_bytes(source)
    except OSError as exc:
        return None, [f"Fichier illisible : {exc}"]
    name = (filename or (source if isinstance(source, str) else "")).lower()
    if name.endswith(EXCEL_EXTENSIONS) or raw[:4] == b"PK\x03\x04":
        return _read_excel_bytes(raw)
    return _read_csv_bytes(raw)


# ---------------------------------------------------------------- ordres
def parse_orders(df: pd.DataFrame | None, max_capacity: float | None = None,
                 day_start: int = 480, day_end: int = 1080,
                 bbox: tuple = TUNISIA_BBOX) -> ParseResult:
    res = ParseResult()
    if df is None or len(df) == 0:
        res.errors.append("Aucun ordre à lire (tableau vide).")
        return res
    df = _normalize_columns(df)
    missing_cols = [c for c in REQUIRED_ORDER_COLS if c not in df.columns]
    if missing_cols:
        res.errors.append("Colonnes obligatoires manquantes : " + ", ".join(missing_cols) + ".")
        return res
    generated_ids = "order_id" not in df.columns
    if generated_ids:
        df = df.copy()
        df.insert(0, "order_id", [f"CMD{i + 1:03d}" for i in range(len(df))])
        res.warnings.append("Colonne order_id absente : identifiants CMD001, CMD002… générés.")

    seen: set[str] = set()
    no_price = 0
    lat_min, lat_max, lon_min, lon_max = bbox

    has_source_line = "source_line" in df.columns   # numéro d'origine (ajouté par le géocodage)
    internal = {"source_line"} | ({"order_id"} if generated_ids else set())

    for pos, (_, row) in enumerate(df.iterrows()):
        line = pos + 2  # ligne 1 = en-tête
        if has_source_line:
            sl, sl_state = _num(row.get("source_line"))
            if sl_state == "ok":
                line = int(sl)
        values = [_clean(row.get(c)) for c in df.columns if c not in internal]
        if all(v is None for v in values):
            continue  # ligne entièrement vide : ignorée silencieusement
        errs: list[str] = []

        oid = _clean(row.get("order_id"))
        oid = str(oid) if oid is not None else None
        if oid is None:
            errs.append("identifiant de commande manquant")
        elif oid in seen:
            errs.append(f"commande dupliquée ({oid})")
        client = _clean(row.get("client"))
        if client is None:
            errs.append("client manquant")
        address = _clean(row.get("address"))
        if address is None:
            res.warnings.append(f"Ligne {line} : adresse vide (la commande reste utilisable).")
            address = ""

        lat, st_lat = _num(row.get("lat"))
        lon, st_lon = _num(row.get("lon"))
        if st_lat != "ok":
            errs.append("latitude manquante" if st_lat == "missing" else "latitude invalide")
        if st_lon != "ok":
            errs.append("longitude manquante" if st_lon == "missing" else "longitude invalide")
        if lat is not None and lon is not None and not (
                lat_min <= lat <= lat_max and lon_min <= lon <= lon_max):
            errs.append(f"coordonnées hors Tunisie ({lat}, {lon})")

        w, st_w = _num(row.get("weight_kg"))
        if st_w != "ok":
            errs.append("poids manquant" if st_w == "missing" else "poids invalide")
        elif w <= 0:
            errs.append("poids ≤ 0")
        elif max_capacity is not None and w > max_capacity:
            errs.append(f"poids {w:g} kg supérieur à la capacité du plus grand véhicule "
                        f"({max_capacity:g} kg)")

        raw_goods = _clean(row.get("goods_type"))
        goods = "standard"
        if raw_goods is not None:
            goods = GOODS_ALIASES.get(str(raw_goods).lower())
            if goods is None:
                errs.append(f"type de marchandise inconnu ({raw_goods}) ; attendu : "
                            + ", ".join(GOODS_TYPES))

        tw_s, tw_e = day_start, day_end
        raw_s, raw_e = _clean(row.get("tw_start")), _clean(row.get("tw_end"))
        try:
            if raw_s is not None:
                tw_s = parse_hhmm(raw_s)
            if raw_e is not None:
                tw_e = parse_hhmm(raw_e)
        except ValueError as exc:
            errs.append(f"créneau : {exc}")
        else:
            if tw_s >= tw_e:
                errs.append(f"créneau incohérent ({hhmm(tw_s)} ≥ {hhmm(tw_e)})")

        svc, st_s = _num(row.get("service_min"))
        if st_s == "missing":
            svc = 10
        elif st_s == "invalid" or svc < 0 or svc > 240:
            errs.append("temps de service invalide (0 à 240 min attendu)")

        price, st_p = _num(row.get("price_tnd"))
        if st_p == "missing":
            price = 0.0
            no_price += 1
        elif st_p == "invalid" or price < 0:
            errs.append("prix invalide")

        if errs:
            res.errors.append(f"Ligne {line} : " + " ; ".join(errs) + ".")
            continue
        seen.add(oid)
        res.orders.append(Order(order_id=oid, client=str(client), address=str(address),
                                lat=lat, lon=lon, weight_kg=w, goods_type=goods,
                                tw_start=tw_s, tw_end=tw_e, service_min=int(svc),
                                price_tnd=float(price)))
    if no_price:
        res.warnings.append(f"{no_price} commande(s) sans prix : la rentabilité sera sous-estimée.")
    if not res.orders and not res.errors:
        res.errors.append("Aucun ordre exploitable.")
    return res


# ---------------------------------------------------------------- flotte
def parse_vehicles_full(df: pd.DataFrame | None) -> tuple[list[Vehicle], list[str], list[str]]:
    """Retourne (véhicules, erreurs, avertissements).

    Colonnes indispensables : kind, capacity_kg. Le coût au km, le coût chauffeur et la durée
    maximale ont une valeur par défaut, TOUJOURS signalée dans les avertissements.
    """
    errors: list[str] = []
    warnings: list[str] = []
    if df is None or len(df) == 0:
        return [], ["Aucun véhicule défini."], []
    df = normalize_vehicle_columns(df)
    missing_cols = [c for c in REQUIRED_VEHICLE_COLS if c not in df.columns]
    if missing_cols:
        return [], ["Colonnes véhicules manquantes : " + ", ".join(missing_cols) + "."], []

    vehicles: list[Vehicle] = []
    seen: set[str] = set()
    defaults_used = {k: 0 for k in VEHICLE_DEFAULTS}
    for pos, (_, row) in enumerate(df.iterrows()):
        line = pos + 1
        if all(_clean(row.get(c)) is None for c in df.columns):
            continue
        errs: list[str] = []
        vid = _clean(row.get("vehicle_id"))
        vid = str(vid) if vid is not None else f"V{line}"
        if vid in seen:
            errs.append(f"identifiant dupliqué ({vid})")
        name = _clean(row.get("name")) or vid
        kind = KIND_ALIASES.get(str(_clean(row.get("kind")) or "").lower())
        if kind is None:
            errs.append("type inconnu ; attendu : " + ", ".join(VEHICLE_KINDS))
        cap, s_cap = _num(row.get("capacity_kg"))
        if s_cap != "ok" or cap <= 0:
            errs.append("capacité invalide (> 0 attendu)")

        opt: dict[str, float] = {}
        labels = {"cost_per_km": "coût au km", "driver_day_cost": "coût chauffeur",
                  "max_hours": "durée max de travail"}
        for col, default in VEHICLE_DEFAULTS.items():
            val, st = _num(row.get(col))
            if st == "missing":
                val = default
                defaults_used[col] += 1
            elif st == "invalid":
                errs.append(f"{labels[col]} invalide")
                continue
            if col == "max_hours" and not (0 < val <= 24):
                errs.append("durée max de travail invalide (0 à 24 h)")
            elif col != "max_hours" and val < 0:
                errs.append(f"{labels[col]} invalide")
            opt[col] = val
        if errs:
            errors.append(f"Véhicule {line} : " + " ; ".join(errs) + ".")
            continue
        seen.add(vid)
        vehicles.append(Vehicle(vehicle_id=vid, name=str(name), kind=kind, capacity_kg=cap,
                                cost_per_km=opt["cost_per_km"],
                                driver_day_cost=opt["driver_day_cost"],
                                max_hours=opt["max_hours"]))
    if defaults_used["cost_per_km"]:
        warnings.append(f"Coût au km absent pour {defaults_used['cost_per_km']} véhicule(s) : "
                        f"{VEHICLE_DEFAULTS['cost_per_km']} TND/km utilisé (hypothèse à remplacer).")
    if defaults_used["driver_day_cost"]:
        warnings.append(f"Coût chauffeur absent pour {defaults_used['driver_day_cost']} "
                        "véhicule(s) : 0 TND/jour utilisé, la rentabilité est surestimée.")
    if defaults_used["max_hours"]:
        warnings.append(f"Durée max de travail absente pour {defaults_used['max_hours']} "
                        f"véhicule(s) : {VEHICLE_DEFAULTS['max_hours']:g} h utilisées.")
    if not vehicles and not errors:
        errors.append("Aucun véhicule exploitable.")
    return vehicles, errors, warnings


def parse_vehicles(df: pd.DataFrame | None) -> tuple[list[Vehicle], list[str]]:
    vehicles, errors, _ = parse_vehicles_full(df)
    return vehicles, errors
