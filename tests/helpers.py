"""Aides communes aux tests."""
from __future__ import annotations

from core.loader import build_instance
from core.models import DEFAULT_DEPOT, Instance, Order, Vehicle
from data.generate import default_fleet_df, generate_orders_df


def demo_instance(n: int = 20, seed: int = 42) -> Instance:
    inst, errors, _ = build_instance(generate_orders_df(n, seed), default_fleet_df(n))
    assert not errors, errors
    return inst


def make_order(oid="OT1", lat=35.83, lon=10.60, w=50.0, goods="standard",
               tw=(480, 1020), service=10, price=30.0) -> Order:
    return Order(oid, "Client", "adresse", lat, lon, w, goods, tw[0], tw[1], service, price)


def make_vehicle(vid="V1", kind="standard", cap=700.0, cost=0.45, day=45.0, hours=8.0) -> Vehicle:
    return Vehicle(vid, vid, kind, cap, cost, day, hours)


def make_instance(orders, vehicles, **kw) -> Instance:
    return Instance(DEFAULT_DEPOT, orders, vehicles, **kw)


def assert_plan_valid(inst: Instance, plan, check_time: bool = True) -> None:
    """Propriétés qu'un plan faisable doit toujours respecter."""
    served = [i for r in plan.routes for i in r.order_ids]
    assert len(served) == len(set(served)), "une commande est servie plusieurs fois"
    all_ids = {o.order_id for o in inst.orders}
    assert set(served) <= all_ids
    assert set(plan.dropped) == all_ids - set(served), "servies + non servies != toutes"
    for r in plan.routes:
        assert r.load_kg <= r.capacity_kg + 1e-9, f"capacité dépassée ({r.vehicle_name})"
        if r.kind != "frigorifique":
            assert all(inst.order(i).goods_type != "frais" for i in r.order_ids), \
                "produit frais dans un véhicule non frigorifique"
        if check_time and r.order_ids:
            assert r.late_count == 0, f"retard sur {r.vehicle_name}"
            assert not r.over_time, f"durée max dépassée ({r.vehicle_name})"
