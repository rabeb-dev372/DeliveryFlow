"""Optimisation des tournées avec OR-Tools (VRP à flotte hétérogène).

Contraintes modélisées :
  - capacité de chaque véhicule (kg) ;
  - compatibilité marchandise / véhicule (produits frais -> frigorifique uniquement) ;
  - créneaux horaires des clients (fenêtres de temps, attente autorisée) ;
  - durée maximale de travail par véhicule (départ -> retour) ;
  - commandes non servables : pénalité très élevée -> elles sont listées, pas de plantage.

Objectif : minimiser le COÛT total (km x coût au km de chaque véhicule + coût chauffeur
par véhicule utilisé), ou la distance totale (objective="distance").

Piège classique : OR-Tools travaille en ENTIERS (mètres, minutes, millimes de dinar)
et distingue « index » interne et « nœud » (manager.IndexToNode / NodeToIndex).
"""
from __future__ import annotations

import time

from ortools.constraint_solver import pywrapcp, routing_enums_pb2

from .evaluate import Plan, evaluate_plan
from .models import Instance

SOLVER_NAME = "Optimisé (OR-Tools)"
DROP_PENALTY = 10_000_000   # = 10 000 TND (en millimes) ou 10 000 km (objectif distance)


def _arc_cost_callback(manager, dist, coef):
    def cb(from_index, to_index):
        a, b = manager.IndexToNode(from_index), manager.IndexToNode(to_index)
        return int(round(dist[a][b] * coef))
    return cb


def solve(inst: Instance, objective: str = "cost", time_limit_s: int = 5,
          use_time_windows: bool = True) -> Plan:
    """Calcule les tournées. Ne lève pas d'exception si tout ne peut pas être servi."""
    t0 = time.perf_counter()
    n, nv = len(inst.orders), len(inst.vehicles)
    if n == 0 or nv == 0:
        return evaluate_plan(inst, SOLVER_NAME, {}, [o.order_id for o in inst.orders], 0.0)

    manager = pywrapcp.RoutingIndexManager(n + 1, nv, 0)
    routing = pywrapcp.RoutingModel(manager)
    keep_alive = []  # références aux callbacks Python (évite leur ramasse-miettes)

    # --- coût d'arc propre à chaque véhicule (millimes = mètres x TND/km)
    for v_idx, veh in enumerate(inst.vehicles):
        coef = veh.cost_per_km if objective == "cost" else 1.0
        cb = _arc_cost_callback(manager, inst.dist_m, coef)
        keep_alive.append(cb)
        routing.SetArcCostEvaluatorOfVehicle(routing.RegisterTransitCallback(cb), v_idx)
        fixed = int(round(veh.driver_day_cost * 1000)) if objective == "cost" else 0
        routing.SetFixedCostOfVehicle(fixed, v_idx)

    # --- capacité
    demands = [0] + [o.demand for o in inst.orders]

    def demand_cb(from_index):
        return demands[manager.IndexToNode(from_index)]

    keep_alive.append(demand_cb)
    demand_idx = routing.RegisterUnaryTransitCallback(demand_cb)
    routing.AddDimensionWithVehicleCapacity(
        demand_idx, 0, [int(v.capacity_kg) for v in inst.vehicles], True, "Capacity")

    # --- temps (trajet + déchargement au nœud de départ)
    service = [0] + [o.service_min for o in inst.orders]

    def time_cb(from_index, to_index):
        a, b = manager.IndexToNode(from_index), manager.IndexToNode(to_index)
        return inst.travel_min[a][b] + service[a]

    keep_alive.append(time_cb)
    time_idx = routing.RegisterTransitCallback(time_cb)
    routing.AddDimension(time_idx, 240, 24 * 60, False, "Time")
    time_dim = routing.GetDimensionOrDie("Time")

    if use_time_windows:
        for node in range(1, n + 1):
            o = inst.orders[node - 1]
            time_dim.CumulVar(manager.NodeToIndex(node)).SetRange(o.tw_start, o.tw_end)
    for v_idx, veh in enumerate(inst.vehicles):
        start, end = routing.Start(v_idx), routing.End(v_idx)
        time_dim.CumulVar(start).SetRange(inst.day_start, inst.day_end)
        time_dim.CumulVar(end).SetRange(inst.day_start, inst.day_end)
        time_dim.SetSpanUpperBoundForVehicle(int(veh.max_hours * 60), v_idx)
        routing.AddVariableMinimizedByFinalizer(time_dim.CumulVar(start))
        routing.AddVariableMinimizedByFinalizer(time_dim.CumulVar(end))

    # --- compatibilité marchandise / véhicule (-1 = commande non servie)
    for node in range(1, n + 1):
        o = inst.orders[node - 1]
        allowed = [v_idx for v_idx, v in enumerate(inst.vehicles) if v.can_carry(o.goods_type)]
        routing.VehicleVar(manager.NodeToIndex(node)).SetValues([-1] + allowed)
        routing.AddDisjunction([manager.NodeToIndex(node)], DROP_PENALTY)

    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    params.local_search_metaheuristic = (
        routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH)
    params.time_limit.seconds = int(time_limit_s)

    solution = routing.SolveWithParameters(params)
    elapsed = time.perf_counter() - t0
    if solution is None:
        plan = evaluate_plan(inst, SOLVER_NAME, {}, [o.order_id for o in inst.orders], elapsed)
        plan.notes.append("Le solveur n'a trouvé aucune solution.")
        return plan

    assignment = {}
    for v_idx, veh in enumerate(inst.vehicles):
        index, seq = routing.Start(v_idx), []
        while not routing.IsEnd(index):
            node = manager.IndexToNode(index)
            if node != 0:
                seq.append(inst.orders[node - 1].order_id)
            index = solution.Value(routing.NextVar(index))
        assignment[veh.vehicle_id] = seq
    return evaluate_plan(inst, SOLVER_NAME, assignment, None, elapsed)
