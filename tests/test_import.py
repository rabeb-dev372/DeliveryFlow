"""Import des fichiers réels du responsable : Excel, en-têtes français, flotte incomplète."""
import io

import pandas as pd

from core.loader import build_instance
from core.models import Depot
from core.solver import solve
from core.templates import ORDERS_TEMPLATE_CSV, VEHICLES_TEMPLATE_CSV
from core.validation import (parse_orders, parse_vehicles_full, read_table_safely)
from tests.helpers import assert_plan_valid


def xlsx_bytes(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    df.to_excel(buf, index=False)
    return buf.getvalue()


ORDERS_XLSX = pd.DataFrame({
    "Client": ["Usine A", "Boutique B"], "Adresse": ["Rue 1, Sousse", "Rue 2, Msaken"],
    "Latitude": [35.83, 35.73], "Longitude": [10.60, 10.58], "Poids": [120, 40],
    "Début": ["08:00", "09:00"], "Fin": ["17:00", "12:00"]})


def test_excel_file_is_read_with_french_headers_and_generated_ids():
    df, msgs = read_table_safely(xlsx_bytes(ORDERS_XLSX), "ordres_du_jour.xlsx")
    assert df is not None and msgs == []
    res = parse_orders(df)
    assert not res.errors and [o.order_id for o in res.orders] == ["CMD001", "CMD002"]
    assert any("order_id absente" in w for w in res.warnings)
    assert res.orders[1].tw_start == 540 and res.orders[1].weight_kg == 40


def test_excel_is_detected_by_content_even_without_extension():
    df, _ = read_table_safely(xlsx_bytes(ORDERS_XLSX))
    assert df is not None and len(df) == 2


def test_corrupted_excel_gives_a_message_not_a_crash():
    df, msgs = read_table_safely(b"PK\x03\x04 ceci n'est pas un vrai fichier", "x.xlsx")
    assert df is None and "Excel illisible" in msgs[0]


def test_empty_excel_sheet_is_reported():
    df, msgs = read_table_safely(xlsx_bytes(pd.DataFrame(columns=["client", "poids"])), "v.xlsx")
    assert df is None and msgs


def test_csv_still_works_through_read_table_safely():
    df, msgs = read_table_safely(ORDERS_TEMPLATE_CSV.encode("utf-8"), "ordres.csv")
    assert df is not None and len(df) == 2 and msgs == []


def test_generated_ids_do_not_make_blank_rows_valid():
    df = ORDERS_XLSX.copy()
    df.loc[2] = [None] * len(df.columns)           # ligne vide au milieu d'un export Excel
    res = parse_orders(df.astype(object))
    assert len(res.orders) == 2 and res.errors == []


def test_minimal_fleet_gets_visible_defaults():
    df = pd.DataFrame([{"kind": "standard", "capacity_kg": 800}])
    vehicles, errors, warnings = parse_vehicles_full(df)
    assert len(vehicles) == 1 and errors == []
    assert vehicles[0].vehicle_id == "V1" and vehicles[0].cost_per_km == 0.5
    assert len(warnings) == 3
    assert any("rentabilité est surestimée" in w for w in warnings)


def test_fleet_with_french_headers():
    df = pd.DataFrame([{"Matricule": "123 TUN 4567", "Type": "Frigo", "Capacité": "1 200",
                        "Coût km": "0,7", "Heures max": 9}])
    vehicles, errors, warnings = parse_vehicles_full(df)
    assert errors == [] and vehicles[0].kind == "frigorifique"
    assert vehicles[0].capacity_kg == 1200 and vehicles[0].cost_per_km == 0.7
    assert vehicles[0].max_hours == 9 and vehicles[0].vehicle_id == "123 TUN 4567"


def test_fleet_errors_are_per_vehicle():
    df = pd.DataFrame([{"kind": "bateau", "capacity_kg": 500},
                       {"kind": "standard", "capacity_kg": "beaucoup"},
                       {"kind": "standard", "capacity_kg": 500, "max_hours": 30}])
    vehicles, errors, _ = parse_vehicles_full(df)
    assert vehicles == [] and len(errors) == 3
    assert errors[0].startswith("Véhicule 1") and errors[2].startswith("Véhicule 3")


def test_the_two_templates_are_valid_files():
    """Le responsable qui importe les modèles tels quels ne doit pas obtenir d'erreur."""
    orders, _ = read_table_safely(ORDERS_TEMPLATE_CSV.encode("utf-8"), "o.csv")
    fleet, _ = read_table_safely(VEHICLES_TEMPLATE_CSV.encode("utf-8"), "v.csv")
    inst, errors, warnings = build_instance(orders.assign(lat=orders["lat"].replace("", "35.83"),
                                                          lon=orders["lon"].replace("", "10.60")),
                                            fleet)
    assert errors == [] and len(inst.orders) == 2 and len(inst.vehicles) == 2


def test_real_style_day_end_to_end_with_a_custom_depot():
    """Fichiers « du responsable » : en-têtes français, flotte minimale, dépôt hors Sousse."""
    orders = pd.DataFrame({
        "Client": ["Usine A", "Usine A", "Boutique B", "Laiterie C"],
        "Adresse": ["a", "b", "c", "d"], "Latitude": [34.74, 34.75, 34.73, 34.76],
        "Longitude": [10.76, 10.77, 10.74, 10.72], "Poids": [100, 150, 40, 200],
        "Marchandise": ["standard", "standard", "standard", "frais"],
        "Prix": [40, 55, 25, 70]}).astype(object)
    fleet = pd.DataFrame([{"Type": "standard", "Capacité": 500},
                          {"Type": "frigorifique", "Capacité": 600}])
    depot = Depot("Dépôt Sfax", 34.74, 10.76)
    inst, errors, warnings = build_instance(orders, fleet, depot)
    assert errors == [] and len(inst.orders) == 4 and len(inst.vehicles) == 2
    plan = solve(inst, time_limit_s=2)
    assert_plan_valid(inst, plan)
    assert plan.dropped == []
    fresh_route = next(r for r in plan.routes if "CMD004" in r.order_ids)
    assert fresh_route.kind == "frigorifique"
