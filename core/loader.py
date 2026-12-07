"""Construit une instance (journée de transport) à partir de deux tableaux."""
from __future__ import annotations

import pandas as pd

from .models import DEFAULT_DEPOT, Depot, Instance
from .validation import parse_orders, parse_vehicles_full


def build_instance(orders_df: pd.DataFrame, vehicles_df: pd.DataFrame,
                   depot: Depot = DEFAULT_DEPOT, day_start: int = 480, day_end: int = 1080,
                   detour: float = 1.3, speed_urban: float = 30.0,
                   speed_inter: float = 55.0) -> tuple[Instance, list[str], list[str]]:
    """Retourne (instance, erreurs, avertissements). Ne lève jamais d'exception
    pour une donnée invalide : les lignes fautives sont écartées et signalées."""
    vehicles, v_errors, v_warnings = parse_vehicles_full(vehicles_df)
    max_cap = max((v.capacity_kg for v in vehicles), default=None)
    parsed = parse_orders(orders_df, max_capacity=max_cap, day_start=day_start,
                          day_end=day_end)
    inst = Instance(depot=depot, orders=parsed.orders, vehicles=vehicles,
                    day_start=day_start, day_end=day_end, detour=detour,
                    speed_urban=speed_urban, speed_inter=speed_inter)
    return inst, parsed.errors + v_errors, parsed.warnings + v_warnings
