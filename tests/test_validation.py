import pandas as pd

from core.models import parse_hhmm
from core.validation import parse_orders, parse_vehicles, read_csv_safely
from data.generate import default_fleet_df, generate_orders_df


def good_row(**kw):
    row = {"order_id": "A1", "client": "C", "address": "x", "lat": 35.83, "lon": 10.60,
           "weight_kg": 50, "goods_type": "standard", "tw_start": "08:00", "tw_end": "12:00",
           "service_min": 10, "price_tnd": 30}
    row.update(kw)
    return row


def test_valid_demo_file_has_no_error():
    res = parse_orders(generate_orders_df(20, 1))
    assert not res.errors and len(res.orders) == 20


def test_missing_required_column():
    res = parse_orders(pd.DataFrame([{"order_id": "A", "client": "C"}]))
    assert res.orders == [] and "Colonnes obligatoires manquantes" in res.errors[0]


def test_error_messages_are_per_line_and_valid_rows_are_kept():
    df = pd.DataFrame([good_row(order_id="A1"),
                       good_row(order_id="A2", lat=None),          # ligne 3
                       good_row(order_id="A3", weight_kg=-5)])    # ligne 4
    res = parse_orders(df)
    assert [o.order_id for o in res.orders] == ["A1"]
    assert any(e.startswith("Ligne 3") and "latitude manquante" in e for e in res.errors)
    assert any(e.startswith("Ligne 4") and "poids" in e for e in res.errors)


def test_duplicate_ids_rejected():
    res = parse_orders(pd.DataFrame([good_row(), good_row()]))
    assert len(res.orders) == 1 and any("dupliquée" in e for e in res.errors)


def test_coordinates_outside_tunisia_rejected():
    res = parse_orders(pd.DataFrame([good_row(lat=48.85, lon=2.35)]))
    assert res.orders == [] and "hors Tunisie" in res.errors[0]


def test_inconsistent_time_window_rejected():
    res = parse_orders(pd.DataFrame([good_row(tw_start="12:00", tw_end="09:00")]))
    assert res.orders == [] and "créneau incohérent" in res.errors[0]


def test_weight_above_largest_vehicle_rejected():
    res = parse_orders(pd.DataFrame([good_row(weight_kg=900)]), max_capacity=700)
    assert res.orders == [] and "capacité" in res.errors[0]


def test_decimal_comma_and_aliases_are_accepted():
    df = pd.DataFrame([{"id": "A1", "client": "C", "adresse": "x", "latitude": "35,83",
                        "longitude": "10,6", "poids": "12,5"}])
    res = parse_orders(df)
    assert not res.errors and res.orders[0].weight_kg == 12.5 and res.orders[0].lat == 35.83


def test_unknown_goods_type_rejected():
    res = parse_orders(pd.DataFrame([good_row(goods_type="explosif")]))
    assert res.orders == [] and "marchandise" in res.errors[0]


def test_empty_dataframe_does_not_crash():
    assert parse_orders(pd.DataFrame()).errors
    assert parse_orders(None).errors


def test_parse_hhmm_formats():
    assert parse_hhmm("08:30") == 510 and parse_hhmm("8h30") == 510 and parse_hhmm("8h") == 480
    for bad in ("25:00", "abc", "12:75", ""):
        try:
            parse_hhmm(bad)
        except ValueError:
            continue
        raise AssertionError(f"{bad!r} aurait dû être rejeté")


def test_read_csv_empty_and_garbage():
    df, errs = read_csv_safely(b"")
    assert df is None and "vide" in errs[0]
    df, errs = read_csv_safely(b"order_id,client\n")
    assert df is None and errs


def test_read_csv_semicolon_and_latin1():
    raw = "order_id;client;address;lat;lon;weight_kg\nA1;Société;rue;35,8;10,6;40\n".encode("cp1252")
    df, msgs = read_csv_safely(raw)
    assert df is not None and len(df) == 1
    assert any("Encodage" in m for m in msgs)
    assert not parse_orders(df).errors


def test_vehicles_validation():
    vehicles, errs = parse_vehicles(default_fleet_df(20))
    assert not errs and len(vehicles) == 3
    bad = default_fleet_df(20)
    bad.loc[0, "capacity_kg"] = -3
    bad.loc[1, "kind"] = "bateau"
    vehicles, errs = parse_vehicles(bad)
    assert len(vehicles) == 1 and len(errs) == 2
