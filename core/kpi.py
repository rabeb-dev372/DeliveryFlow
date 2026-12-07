"""Indicateurs d'un transporteur : coût, remplissage, ponctualité, rentabilité."""
from __future__ import annotations

import pandas as pd

from .evaluate import Plan
from .models import Instance, hhmm

DROP_PENALTY_TND = 10_000.0


def summarize(plan: Plan, inst: Instance) -> dict:
    used = [r for r in plan.routes if r.order_ids]
    served = sum(len(r.order_ids) for r in used)
    km = sum(r.distance_m for r in used) / 1000
    cost = sum(r.cost_tnd for r in used)
    revenue = sum(r.revenue_tnd for r in used)
    late = sum(r.late_count for r in used)
    return {
        "method": plan.method,
        "orders": len(inst.orders),
        "served": served,
        "dropped": len(plan.dropped),
        "service_rate_pct": 100 * served / len(inst.orders) if inst.orders else 0.0,
        "vehicles_used": len(used),
        "km": km,
        "cost_tnd": cost,
        "revenue_tnd": revenue,
        "profit_tnd": revenue - cost,
        "margin_pct": 100 * (revenue - cost) / revenue if revenue > 0 else 0.0,
        "cost_per_km": cost / km if km > 0 else 0.0,
        "cost_per_order": cost / served if served else float("nan"),
        "km_per_order": km / served if served else float("nan"),
        "avg_fill_pct": 100 * sum(r.fill_rate for r in used) / len(used) if used else 0.0,
        "on_time_pct": 100 * (served - late) / served if served else 100.0,
        "late_orders": late,
        "over_time_routes": sum(1 for r in used if r.over_time),
        "solve_time_s": plan.solve_time_s,
    }


def penalized_cost(plan: Plan, inst: Instance, penalty: float = DROP_PENALTY_TND) -> float:
    """Coût + pénalité par commande non servie : permet de comparer deux plans honnêtement."""
    return summarize(plan, inst)["cost_tnd"] + penalty * len(plan.dropped)


def gain_pct(reference: float, value: float) -> float:
    """Gain relatif en % (positif = `value` est meilleur, c.-à-d. plus petit)."""
    if reference is None or value is None or reference != reference or value != value:
        return float("nan")
    return 100 * (reference - value) / reference if reference > 0 else 0.0


def compare_table(plans: dict, inst: Instance) -> pd.DataFrame:
    rows = []
    for name, plan in plans.items():
        s = summarize(plan, inst)
        rows.append({
            "Méthode": name,
            "Servies": f"{s['served']}/{s['orders']}",
            "Véhicules": s["vehicles_used"],
            "Distance (km)": round(s["km"], 1),
            "Coût (TND)": round(s["cost_tnd"], 1),
            "Revenu (TND)": round(s["revenue_tnd"], 1),
            "Rentabilité (TND)": round(s["profit_tnd"], 1),
            "Remplissage (%)": round(s["avg_fill_pct"], 1),
            "À l'heure (%)": round(s["on_time_pct"], 1),
            "Dépassements d'horaire": s["over_time_routes"],
            "Calcul (s)": round(s["solve_time_s"], 2),
        })
    return pd.DataFrame(rows)


def route_table(plan: Plan, inst: Instance) -> pd.DataFrame:
    rows = []
    for r in plan.routes:
        if not r.order_ids:
            continue
        rows.append({
            "Véhicule": r.vehicle_name,
            "Type": r.kind,
            "Arrêts": len(r.order_ids),
            "Départ": hhmm(r.depart_min),
            "Retour": hhmm(r.return_min),
            "Durée (h)": round(r.span_min / 60, 2),
            "Distance (km)": round(r.km, 1),
            "Charge (kg)": round(r.load_kg),
            "Remplissage (%)": round(100 * r.fill_rate, 1),
            "Coût (TND)": round(r.cost_tnd, 1),
            "Revenu (TND)": round(r.revenue_tnd, 1),
            "Rentabilité (TND)": round(r.profit_tnd, 1),
            "En retard": r.late_count,
        })
    return pd.DataFrame(rows)


def stops_table(plan: Plan, inst: Instance) -> pd.DataFrame:
    """Feuille de route détaillée : un arrêt par ligne (heures prévues)."""
    rows = []
    for r in plan.routes:
        for k, s in enumerate(r.stops, start=1):
            o = inst.order(s.order_id)
            rows.append({
                "Véhicule": r.vehicle_name, "Arrêt": k, "Commande": o.order_id,
                "Client": o.client, "Adresse": o.address,
                "Arrivée": hhmm(s.arrival), "Début service": hhmm(s.service_start),
                "Créneau": f"{hhmm(o.tw_start)}-{hhmm(o.tw_end)}",
                "Attente (min)": s.wait, "Retard (min)": s.late_min,
                "Poids (kg)": o.weight_kg,
            })
    return pd.DataFrame(rows)
