import math
from datetime import date, datetime

import pytest

from core import kpi
from core.baseline import naive_plan
from core.solver import solve
from core.tracking import InvalidTransition, TrackingDB, UnknownOrder
from tests.helpers import demo_instance


@pytest.fixture()
def setup():
    inst = demo_instance(12, 3)
    db = TrackingDB()
    cid = db.ensure_default_company("Test Co")
    db.load_instance(cid, inst)
    return inst, db, cid


# ------------------------------------------------------------------ statuts
def test_initial_status_and_valid_chain_with_history(setup):
    _, db, cid = setup
    oid = "OT001"
    assert db.status(cid, oid) == "en_attente"
    for new in ("planifiee", "en_route", "livree"):
        db.transition(cid, oid, new, ts=datetime(2026, 11, 16, 9, 0))
    hist = db.history(cid, oid)
    assert list(hist["new_status"]) == ["planifiee", "en_route", "livree"]
    assert list(hist["old_status"]) == ["en_attente", "planifiee", "en_route"]
    assert hist["ts"].is_monotonic_increasing


@pytest.mark.parametrize("path", [
    ["en_route"],                              # saut d'étape
    ["livree"],                                # livrée sans être partie
    ["planifiee", "livree"],                   # sans passer par « en route »
])
def test_invalid_transitions_are_rejected_and_not_recorded(setup, path):
    _, db, cid = setup
    with pytest.raises(InvalidTransition):
        for s in path:
            db.transition(cid, "OT002", s)
    assert len(db.history(cid, "OT002")) == len(path) - 1   # seules les étapes valides sont écrites


def test_delivered_is_final_and_failure_can_be_rescheduled(setup):
    _, db, cid = setup
    for s in ("planifiee", "en_route", "livree"):
        db.transition(cid, "OT003", s)
    with pytest.raises(InvalidTransition):
        db.transition(cid, "OT003", "echec")
    for s in ("planifiee", "en_route", "echec", "en_attente"):
        db.transition(cid, "OT004", s)
    assert db.status(cid, "OT004") == "en_attente"


def test_unknown_order_and_unknown_status(setup):
    _, db, cid = setup
    with pytest.raises(UnknownOrder):
        db.transition(cid, "NOPE", "planifiee")
    with pytest.raises(InvalidTransition):
        db.transition(cid, "OT001", "teleportee")


def test_simulation_marks_every_served_order_and_produces_proofs(setup):
    inst, db, cid = setup
    plan = solve(inst, time_limit_s=2)
    res = db.simulate_execution(cid, plan, date(2026, 11, 16), fail_prob=0.25, seed=7)
    served = sum(len(r.order_ids) for r in plan.routes)
    assert res["livree"] + res["echec"] == served
    counts = db.counts(cid)
    assert counts["livree"] == res["livree"] and counts["echec"] == res["echec"]
    proof = db.delivery_proof(cid)
    assert len(proof) == res["livree"]
    assert proof["livree_le"].str.startswith("2026-11-16").all()


def test_simulation_is_reproducible(setup):
    inst, _, _ = setup
    plan = naive_plan(inst)
    outcomes = []
    for _ in range(2):
        db = TrackingDB()
        cid = db.ensure_default_company("Sim Co")
        db.load_instance(cid, inst)
        outcomes.append(db.simulate_execution(cid, plan, date(2026, 11, 16), 0.3, seed=11))
    assert outcomes[0] == outcomes[1]


def test_save_plan_writes_routes_and_stops(setup):
    inst, db, cid = setup
    plan = solve(inst, time_limit_s=2)
    db.save_plan(cid, plan, date(2026, 11, 16))
    n_routes = db.conn.execute("SELECT COUNT(*) FROM routes WHERE company_id=?", (cid,)).fetchone()[0]
    n_stops = db.conn.execute("SELECT COUNT(*) FROM route_stops").fetchone()[0]
    assert n_routes == sum(1 for r in plan.routes if r.order_ids)
    assert n_stops == sum(len(r.order_ids) for r in plan.routes)


# ------------------------------------------------------------------ KPI
def test_kpi_profit_is_revenue_minus_cost_and_ranges(setup):
    inst, _, _ = setup
    plan = solve(inst, time_limit_s=2)
    s = kpi.summarize(plan, inst)
    assert math.isclose(s["profit_tnd"], s["revenue_tnd"] - s["cost_tnd"])
    assert 0 <= s["avg_fill_pct"] <= 100 and 0 <= s["on_time_pct"] <= 100
    assert s["served"] + s["dropped"] == s["orders"]
    for r in plan.routes:
        assert 0 <= r.fill_rate <= 1


def test_kpi_cost_equals_sum_of_route_costs(setup):
    inst, _, _ = setup
    plan = naive_plan(inst)
    assert math.isclose(kpi.summarize(plan, inst)["cost_tnd"],
                        sum(r.cost_tnd for r in plan.routes))


def test_gain_pct():
    assert kpi.gain_pct(200, 150) == 25
    assert kpi.gain_pct(0, 10) == 0
    assert math.isnan(kpi.gain_pct(float("nan"), 3))


def test_tables_are_consistent(setup):
    inst, _, _ = setup
    plan = solve(inst, time_limit_s=2)
    assert len(kpi.stops_table(plan, inst)) == sum(len(r.order_ids) for r in plan.routes)
    assert len(kpi.route_table(plan, inst)) == sum(1 for r in plan.routes if r.order_ids)
    assert len(kpi.compare_table({"a": plan, "b": naive_plan(inst)}, inst)) == 2
