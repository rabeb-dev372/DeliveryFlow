"""Vérifie le calcul des horaires et des coûts sur des cas simples à résultat connu."""
import math

from core.evaluate import evaluate_plan, evaluate_route
from tests.helpers import make_instance, make_order, make_vehicle


def test_single_stop_cost_distance_and_loads():
    o = make_order("A", lat=35.83, lon=10.62, w=100, tw=(480, 1020), service=10, price=40)
    v = make_vehicle(cost=0.5, day=40, cap=500)
    inst = make_instance([o], [v])
    r = evaluate_route(inst, v, ["A"])
    d = inst.dist_m[0][1] + inst.dist_m[1][0]
    assert r.distance_m == d
    assert math.isclose(r.cost_tnd, d / 1000 * 0.5 + 40)
    assert r.load_kg == 100 and math.isclose(r.fill_rate, 0.2)
    assert math.isclose(r.profit_tnd, 40 - r.cost_tnd)
    assert r.late_count == 0 and not r.over_time


def test_empty_route_costs_nothing():
    v = make_vehicle()
    inst = make_instance([make_order("A")], [v])
    r = evaluate_route(inst, v, [])
    assert r.cost_tnd == 0 and r.distance_m == 0 and r.order_ids == []


def test_departure_avoids_useless_waiting():
    """Créneau 10h-11h, client proche : le chauffeur part pour arriver à 10h, sans attendre."""
    o = make_order("A", lat=35.82, lon=10.60, tw=(600, 660), service=10)
    v = make_vehicle()
    inst = make_instance([o], [v])
    r = evaluate_route(inst, v, ["A"])
    travel = inst.travel_min[0][1]
    assert r.stops[0].wait == 0
    assert r.stops[0].service_start == 600
    assert r.depart_min == 600 - travel
    assert r.span_min == travel + 10 + inst.travel_min[1][0]


def test_unreachable_window_is_reported_late():
    """Créneau 08:00-08:01 pour un client éloigné : la tournée est signalée en retard."""
    o = make_order("A", lat=35.777, lon=10.826, tw=(480, 481))
    v = make_vehicle()
    inst = make_instance([o], [v])
    r = evaluate_route(inst, v, ["A"])
    assert r.late_count == 1 and r.stops[0].late_min > 0


def test_over_time_flag_when_max_hours_exceeded():
    orders = [make_order(f"A{i}", lat=35.78, lon=10.82 + i * 0.01, service=60) for i in range(5)]
    v = make_vehicle(hours=2.0)
    inst = make_instance(orders, [v])
    r = evaluate_route(inst, v, [o.order_id for o in orders])
    assert r.over_time


def test_plan_lists_dropped_orders():
    inst = make_instance([make_order("A"), make_order("B")], [make_vehicle()])
    plan = evaluate_plan(inst, "test", {"V1": ["A"]})
    assert plan.dropped == ["B"]
