"""Évaluation d'une tournée : horaires, retards, distance, coût, rentabilité.

C'est la SOURCE UNIQUE des chiffres : les tournées naïves, « plus proche voisin » et
optimisées sont toutes évaluées par les mêmes fonctions, donc comparables.

Règle d'horaire : le chauffeur part le plus tard possible sans retard ni dépassement
de la fin de journée, puis le plus tôt possible parmi les départs de durée minimale
(il évite ainsi d'attendre inutilement devant un client).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .models import Instance, Vehicle


@dataclass
class StopInfo:
    order_id: str
    arrival: int          # arrivée chez le client (min)
    service_start: int    # début du déchargement (après attente éventuelle)
    wait: int             # attente avant l'ouverture du créneau
    departure: int        # fin du déchargement
    late_min: int         # retard par rapport à la fin du créneau (0 = à l'heure)


@dataclass
class RouteResult:
    vehicle_id: str
    vehicle_name: str
    kind: str
    order_ids: list
    stops: list
    distance_m: int
    depart_min: int
    return_min: int
    span_min: int
    load_kg: float
    capacity_kg: float
    cost_tnd: float
    revenue_tnd: float
    late_count: int
    over_time: bool       # durée max dépassée ou retour après la fin de journée

    @property
    def km(self) -> float:
        return self.distance_m / 1000

    @property
    def fill_rate(self) -> float:
        return self.load_kg / self.capacity_kg if self.capacity_kg else 0.0

    @property
    def profit_tnd(self) -> float:
        return self.revenue_tnd - self.cost_tnd


@dataclass
class Plan:
    method: str
    routes: list
    dropped: list
    solve_time_s: float = 0.0
    notes: list = field(default_factory=list)


def _simulate(inst: Instance, nodes: list[int], depart: int):
    t, prev, late, stops = depart, 0, 0, []
    for node in nodes:
        o = inst.orders[node - 1]
        arrival = t + inst.travel_min[prev][node]
        start = max(arrival, o.tw_start)
        late_min = max(0, start - o.tw_end)
        if late_min > 0:
            late += 1
        t = start + o.service_min
        stops.append(StopInfo(o.order_id, arrival, start, start - arrival, t, late_min))
        prev = node
    return stops, t + inst.travel_min[prev][0], late


def _best_departure(inst: Instance, nodes: list[int]) -> int:
    def ok(s: int) -> bool:
        _, ret, late = _simulate(inst, nodes, s)
        return late == 0 and ret <= inst.day_end

    lo = inst.day_start
    if not ok(lo):
        return lo                      # tournée irréalisable : on part à l'ouverture
    hi = inst.day_end
    while lo < hi:                     # plus grand départ réalisable
        mid = (lo + hi + 1) // 2
        if ok(mid):
            lo = mid
        else:
            hi = mid - 1
    s_max = lo
    _, ret_max, _ = _simulate(inst, nodes, s_max)
    best_span = ret_max - s_max
    lo, hi = inst.day_start, s_max     # plus petit départ de même durée minimale
    while lo < hi:
        mid = (lo + hi) // 2
        _, ret, _ = _simulate(inst, nodes, mid)
        if ret - mid <= best_span:
            hi = mid
        else:
            lo = mid + 1
    return lo


def evaluate_route(inst: Instance, vehicle: Vehicle, order_ids: list[str]) -> RouteResult:
    if not order_ids:
        return RouteResult(vehicle.vehicle_id, vehicle.name, vehicle.kind, [], [], 0,
                           inst.day_start, inst.day_start, 0, 0.0, vehicle.capacity_kg,
                           0.0, 0.0, 0, False)
    nodes = [inst.order_index[i] for i in order_ids]
    path = [0] + nodes + [0]
    distance = sum(inst.dist_m[a][b] for a, b in zip(path, path[1:]))
    depart = _best_departure(inst, nodes)
    stops, ret, late = _simulate(inst, nodes, depart)
    orders = [inst.orders[n - 1] for n in nodes]
    span = ret - depart
    cost = distance / 1000 * vehicle.cost_per_km + vehicle.driver_day_cost
    return RouteResult(
        vehicle_id=vehicle.vehicle_id, vehicle_name=vehicle.name, kind=vehicle.kind,
        order_ids=list(order_ids), stops=stops, distance_m=distance, depart_min=depart,
        return_min=ret, span_min=span, load_kg=sum(o.weight_kg for o in orders),
        capacity_kg=vehicle.capacity_kg, cost_tnd=cost,
        revenue_tnd=sum(o.price_tnd for o in orders), late_count=late,
        over_time=span > vehicle.max_hours * 60 or ret > inst.day_end,
    )


def evaluate_plan(inst: Instance, method: str, assignment: dict, dropped: list | None = None,
                  solve_time_s: float = 0.0) -> Plan:
    """assignment : {vehicle_id: [order_id, ...]} dans l'ordre de passage."""
    routes = [evaluate_route(inst, v, assignment.get(v.vehicle_id, [])) for v in inst.vehicles]
    if dropped is None:
        served = {i for r in routes for i in r.order_ids}
        dropped = [o.order_id for o in inst.orders if o.order_id not in served]
    return Plan(method=method, routes=routes, dropped=list(dropped), solve_time_s=solve_time_s)
