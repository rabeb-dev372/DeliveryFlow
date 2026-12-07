"""Méthodes de référence (ce que ferait un planificateur sans outil).

Sans comparaison, le gain de l'optimisation ne se démontre pas. Deux références :

1. naïf : ordres pris dans l'ordre du fichier, répartis à tour de rôle entre les
   véhicules (en respectant au moins capacité et compatibilité frigorifique) ;
2. plus proche voisin : chaque véhicule va toujours au client réalisable le plus
   proche (capacité, compatibilité, créneau, durée max et fin de journée respectés).
   C'est la référence HONNÊTE : c'est ce qu'un chauffeur expérimenté fait « de tête ».
"""
from __future__ import annotations

import time

from .evaluate import Plan, evaluate_plan
from .models import Instance

NAIVE_NAME = "Naïf (ordre du fichier)"
NN_NAME = "Plus proche voisin"


def naive_plan(inst: Instance) -> Plan:
    t0 = time.perf_counter()
    nv = len(inst.vehicles)
    assign = {v.vehicle_id: [] for v in inst.vehicles}
    load = {v.vehicle_id: 0.0 for v in inst.vehicles}
    dropped, ptr = [], 0
    for o in inst.orders:
        for k in range(nv):
            v = inst.vehicles[(ptr + k) % nv]
            if v.can_carry(o.goods_type) and load[v.vehicle_id] + o.weight_kg <= v.capacity_kg:
                assign[v.vehicle_id].append(o.order_id)
                load[v.vehicle_id] += o.weight_kg
                ptr = (ptr + k + 1) % nv
                break
        else:
            dropped.append(o.order_id)
    return evaluate_plan(inst, NAIVE_NAME, assign, dropped, time.perf_counter() - t0)


def nearest_neighbor_plan(inst: Instance) -> Plan:
    t0 = time.perf_counter()
    remaining = list(range(1, len(inst.orders) + 1))
    # véhicules standard d'abord, le frigorifique ensuite (il récupère les produits frais)
    ordered = sorted(inst.vehicles, key=lambda v: v.kind == "frigorifique")
    assign = {v.vehicle_id: [] for v in inst.vehicles}
    for v in ordered:
        pos, t, load = 0, inst.day_start, 0.0
        max_span = v.max_hours * 60
        while True:
            best = None
            for node in remaining:
                o = inst.orders[node - 1]
                if not v.can_carry(o.goods_type) or load + o.weight_kg > v.capacity_kg:
                    continue
                start = max(t + inst.travel_min[pos][node], o.tw_start)
                if start > o.tw_end:
                    continue
                finish = start + o.service_min
                back = finish + inst.travel_min[node][0]
                if back > inst.day_end or back - inst.day_start > max_span:
                    continue
                key = (inst.dist_m[pos][node], node)
                if best is None or key < best[0]:
                    best = (key, node, finish)
            if best is None:
                break
            _, node, finish = best
            assign[v.vehicle_id].append(inst.orders[node - 1].order_id)
            remaining.remove(node)
            load += inst.orders[node - 1].weight_kg
            t, pos = finish, node
    dropped = [inst.orders[n - 1].order_id for n in remaining]
    return evaluate_plan(inst, NN_NAME, assign, dropped, time.perf_counter() - t0)
