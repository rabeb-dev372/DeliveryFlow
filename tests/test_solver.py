"""Trois cas exigés par le cahier des charges : normal, erreur, limite — plus les propriétés."""
import pytest

from core import kpi
from core.baseline import naive_plan, nearest_neighbor_plan
from core.loader import build_instance
from core.solver import solve
from data.generate import default_fleet_df, generate_orders_df
from tests.helpers import (assert_plan_valid, demo_instance, make_instance, make_order,
                           make_vehicle)

TL = 3  # secondes de calcul par test


# ------------------------------------------------------------------ cas NORMAL
def test_normal_case_valid_complete_and_cheaper_than_baselines():
    inst = demo_instance(20, 42)
    opt, nn, naive = solve(inst, time_limit_s=TL), nearest_neighbor_plan(inst), naive_plan(inst)
    assert_plan_valid(inst, opt)
    assert opt.dropped == [], "toutes les commandes de la démo doivent pouvoir être servies"
    assert_plan_valid(inst, nn)
    assert kpi.penalized_cost(opt, inst) <= kpi.penalized_cost(nn, inst)
    assert kpi.penalized_cost(opt, inst) < kpi.penalized_cost(naive, inst)


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_property_optimized_never_worse_than_baselines(seed):
    inst = demo_instance(20, seed)
    opt = solve(inst, time_limit_s=TL)
    assert_plan_valid(inst, opt)
    for baseline in (naive_plan(inst), nearest_neighbor_plan(inst)):
        assert kpi.penalized_cost(opt, inst) <= kpi.penalized_cost(baseline, inst) + 1e-6


def test_fresh_goods_only_in_refrigerated_vehicle():
    inst = demo_instance(30, 7)
    plan = solve(inst, time_limit_s=TL)
    fresh = {o.order_id for o in inst.orders if o.goods_type == "frais"}
    assert fresh, "le jeu de test doit contenir des produits frais"
    for r in plan.routes:
        if r.kind != "frigorifique":
            assert not fresh & set(r.order_ids)


def test_distance_objective_is_not_longer_than_cost_objective():
    inst = demo_instance(20, 42)
    by_cost = solve(inst, "cost", TL)
    by_dist = solve(inst, "distance", TL)
    km = lambda p: sum(r.distance_m for r in p.routes)
    assert km(by_dist) <= km(by_cost) * 1.02   # tolérance : heuristique, temps limité


def test_same_seed_same_data():
    assert generate_orders_df(20, 5).equals(generate_orders_df(20, 5))
    assert not generate_orders_df(20, 5).equals(generate_orders_df(20, 6))


# ------------------------------------------------------------------ cas ERREUR
def test_error_malformed_orders_do_not_crash_the_pipeline():
    df = generate_orders_df(10, 1).astype(object)   # comme un CSV lu en texte
    df.loc[2, "lat"] = ""            # coordonnée manquante
    df.loc[4, "weight_kg"] = "abc"   # poids invalide
    df.loc[6, "order_id"] = df.loc[5, "order_id"]  # doublon
    inst, errors, _ = build_instance(df, default_fleet_df(10))
    assert len(errors) == 3 and len(inst.orders) == 7
    assert_plan_valid(inst, solve(inst, time_limit_s=TL))


def test_error_no_vehicle_means_everything_dropped_without_crash():
    inst, errors, _ = build_instance(generate_orders_df(5, 1), default_fleet_df(5).iloc[0:0])
    assert errors
    plan = solve(inst, time_limit_s=1)
    assert plan.routes == [] and len(plan.dropped) == len(inst.orders)


# ------------------------------------------------------------------ cas LIMITE
def test_limit_zero_orders():
    inst = make_instance([], [make_vehicle()])
    plan = solve(inst, time_limit_s=1)
    assert plan.dropped == [] and all(not r.order_ids for r in plan.routes)
    assert kpi.summarize(plan, inst)["cost_tnd"] == 0


def test_limit_single_order():
    inst = make_instance([make_order("A", w=80)], [make_vehicle()])
    plan = solve(inst, time_limit_s=1)
    assert_plan_valid(inst, plan)
    assert plan.routes[0].order_ids == ["A"] and plan.dropped == []


def test_limit_insufficient_capacity_drops_orders_instead_of_crashing():
    orders = [make_order(f"A{i}", w=400, lat=35.83 + i * 0.01) for i in range(4)]
    inst = make_instance(orders, [make_vehicle(cap=500)])
    plan = solve(inst, time_limit_s=TL)
    assert_plan_valid(inst, plan)
    assert len(plan.dropped) == 3          # un seul colis de 400 kg tient dans 500 kg


def test_limit_order_heavier_than_every_vehicle_is_dropped():
    inst = make_instance([make_order("A", w=2000), make_order("B", w=10)], [make_vehicle(cap=500)])
    plan = solve(inst, time_limit_s=TL)
    assert plan.dropped == ["A"]


def test_limit_fresh_goods_without_refrigerated_vehicle_are_dropped():
    inst = make_instance([make_order("A", goods="frais"), make_order("B")],
                         [make_vehicle("V1", "standard")])
    plan = solve(inst, time_limit_s=TL)
    assert plan.dropped == ["A"]


def test_limit_unreachable_time_window_is_dropped():
    far = make_order("A", lat=35.777, lon=10.826, tw=(480, 481))   # Monastir, créneau d'une minute
    inst = make_instance([far, make_order("B")], [make_vehicle()])
    plan = solve(inst, time_limit_s=TL)
    assert "A" in plan.dropped and "B" not in plan.dropped


def test_limit_max_hours_is_enforced():
    orders = [make_order(f"A{i}", lat=35.78, lon=10.70 + i * 0.02, service=45) for i in range(6)]
    inst = make_instance(orders, [make_vehicle(hours=3.0)])
    plan = solve(inst, time_limit_s=TL)
    assert_plan_valid(inst, plan)
    assert plan.routes[0].span_min <= 180
    assert 0 < len(plan.dropped) < 6      # 3 h ne suffisent pas pour les 6 arrêts


def test_limit_fifty_orders():
    inst = demo_instance(50, 3)
    plan = solve(inst, time_limit_s=TL)
    assert_plan_valid(inst, plan)
    assert plan.solve_time_s < TL + 5
