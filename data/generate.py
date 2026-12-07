"""Génération de données FICTIVES et reproductibles (graine fixe).

Toutes les coordonnées sont approximatives et tous les chiffres (poids, prix, coûts)
sont des HYPOTHÈSES de démonstration : à remplacer par les valeurs recueillies lors
des entretiens avec les transporteurs.

Usage :  python -m data.generate --n 20 --seed 42 --out data/samples
"""
from __future__ import annotations

import argparse
import random
from pathlib import Path

import pandas as pd

from core.distance import road_distance_m
from core.models import DEFAULT_DEPOT, hhmm

# (zone, lat, lon, écart-type en degrés, probabilité) : 70 % de points proches, 30 % éloignés
CLUSTERS = [
    ("Sousse centre / Corniche", 35.8256, 10.6369, 0.006, 0.25),
    ("Sahloul / Khezama", 35.8380, 10.5920, 0.007, 0.20),
    ("Hammam Sousse / Chatt Meriem", 35.8600, 10.5990, 0.007, 0.15),
    ("Akouda / Kantaoui", 35.8690, 10.5710, 0.006, 0.10),
    ("Msaken", 35.7300, 10.5800, 0.006, 0.10),
    ("Monastir", 35.7770, 10.8260, 0.007, 0.12),
    ("Kalaa Kebira", 35.8670, 10.5340, 0.005, 0.08),
]

# (nom du client expéditeur, type de marchandise, probabilité, plage de poids en kg)
CLIENTS = [
    ("Usine textile", "standard", 0.30, (30, 150)),
    ("Boutique en ligne", "standard", 0.45, (3, 40)),
    ("Laiterie (produits frais)", "frais", 0.25, (40, 180)),
]


def generate_orders_df(n_orders: int = 20, seed: int = 42) -> pd.DataFrame:
    """Ordres de transport fictifs, format CSV de l'application."""
    rng = random.Random(seed)
    depot = DEFAULT_DEPOT
    rows = []
    for k in range(1, n_orders + 1):
        zone, lat0, lon0, sigma, _ = rng.choices(CLUSTERS, weights=[c[4] for c in CLUSTERS])[0]
        lat = round(lat0 + rng.gauss(0, sigma), 5)
        lon = round(lon0 + rng.gauss(0, sigma * 1.1), 5)
        client, goods, _, (w_lo, w_hi) = rng.choices(CLIENTS, weights=[c[2] for c in CLIENTS])[0]
        weight = rng.randint(w_lo, w_hi)
        if rng.random() < 0.5:                       # créneau ouvert toute la journée
            tw_s, tw_e = 8 * 60, 17 * 60
        else:                                        # créneau de 3 h
            start_h = rng.choice([8, 9, 10, 11, 12, 13, 14])
            tw_s, tw_e = start_h * 60, (start_h + 3) * 60
        d_km = road_distance_m(depot.lat, depot.lon, lat, lon) / 1000
        rows.append({
            "order_id": f"OT{k:03d}",
            "client": client,
            "address": f"{zone} - adresse fictive n°{rng.randint(1, 40)}",
            "lat": lat, "lon": lon,
            "weight_kg": weight,
            "goods_type": goods,
            "tw_start": hhmm(tw_s), "tw_end": hhmm(tw_e),
            "service_min": int(5 + min(15, weight / 20)),
            "price_tnd": round(12 + 1.1 * d_km + 0.06 * weight, 1),   # tarif HYPOTHÉTIQUE
        })
    return pd.DataFrame(rows)


def default_fleet_df(n_orders: int = 20) -> pd.DataFrame:
    """Flotte hétérogène fictive, dimensionnée selon le nombre d'ordres."""
    n_std = 2 + (n_orders > 25) + (n_orders > 40)
    n_frigo = 1 + (n_orders > 35)
    rows = []
    for i in range(1, n_std + 1):
        rows.append({"vehicle_id": f"V{len(rows) + 1}", "name": f"Fourgonnette {i}",
                     "kind": "standard", "capacity_kg": 700, "cost_per_km": 0.45,
                     "driver_day_cost": 45.0, "max_hours": 8})
    for i in range(1, n_frigo + 1):
        rows.append({"vehicle_id": f"V{len(rows) + 1}", "name": f"Camion frigorifique {i}",
                     "kind": "frigorifique", "capacity_kg": 1000, "cost_per_km": 0.75,
                     "driver_day_cost": 50.0, "max_hours": 8})
    return pd.DataFrame(rows)


def main() -> None:
    ap = argparse.ArgumentParser(description="Génère des CSV de démonstration.")
    ap.add_argument("--n", type=int, default=20, help="nombre d'ordres")
    ap.add_argument("--seed", type=int, default=42, help="graine aléatoire")
    ap.add_argument("--out", default="data/samples", help="dossier de sortie")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    generate_orders_df(args.n, args.seed).to_csv(out / "orders_demo.csv", index=False)
    default_fleet_df(args.n).to_csv(out / "vehicles_demo.csv", index=False)
    print(f"Fichiers écrits dans {out}/ : orders_demo.csv, vehicles_demo.csv")


if __name__ == "__main__":
    main()
