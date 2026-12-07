"""Test de bout en bout de l'interface Streamlit (sans navigateur)."""
from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

APP = str(Path(__file__).resolve().parents[1] / "app.py")


def new_app(**state):
    at = AppTest.from_file(APP, default_timeout=120)
    for key, value in state.items():
        at.session_state[key] = value
    return at


def texts(elements):
    return [e.value for e in elements]


def test_app_starts_empty_and_guides_the_user():
    at = new_app().run()
    assert not at.exception, texts(at.exception)
    assert len(at.tabs) == 6
    assert len(at.session_state["orders_df"]) == 0
    assert any("Pour commencer" in t for t in texts(at.markdown))
    assert any("Importez d'abord" in t for t in texts(at.info))
    assert not [b for b in at.button if b.key == "btn_plan"]   # pas de calcul sans données


def test_empty_app_shows_no_error_before_any_import():
    at = new_app().run()
    assert not at.error, texts(at.error)


def test_journey_with_imported_style_data():
    """Données « du responsable » injectées comme après un import : calcul, suivi, preuves."""
    orders = pd.DataFrame({
        "order_id": [f"CMD{i:03d}" for i in range(1, 9)],
        "client": ["Usine A", "Boutique B"] * 4,
        "address": [f"adresse {i}" for i in range(1, 9)],
        "lat": [35.82, 35.83, 35.84, 35.85, 35.81, 35.86, 35.79, 35.78],
        "lon": [10.60, 10.61, 10.62, 10.63, 10.59, 10.64, 10.58, 10.57],
        "weight_kg": [50, 80, 120, 60, 40, 90, 30, 100],
        "goods_type": ["standard"] * 6 + ["frais"] * 2,
        "price_tnd": [30, 40, 55, 35, 25, 45, 20, 50]}).astype(object)
    fleet = pd.DataFrame([{"kind": "standard", "capacity_kg": 500},
                          {"kind": "frigorifique", "capacity_kg": 500}])
    at = new_app(orders_df=orders, vehicles_base=fleet).run()
    assert not at.exception, texts(at.exception)
    assert any("Coût au km absent" in t for t in texts(at.info))   # valeurs par défaut signalées

    at.slider(key="time_limit").set_value(2)
    at.run()
    at.button(key="btn_plan").click().run()
    assert not at.exception, texts(at.exception)
    plans = at.session_state["plans"]
    assert len(plans) == 3
    opt = plans["Optimisé (OR-Tools)"]
    assert opt.dropped == []

    at.button(key="btn_save").click().run()
    assert at.session_state["db"].counts()["planifiee"] == 8
    at.button(key="btn_sim").click().run()
    assert not at.exception, texts(at.exception)
    counts = at.session_state["db"].counts()
    assert counts["livree"] + counts["echec"] == 8


def test_demo_mode_still_available_but_not_loaded_by_default():
    at = new_app().run()
    assert len(at.session_state["orders_df"]) == 0
    at.button(key="btn_demo").click().run()
    assert not at.exception, texts(at.exception)
    assert len(at.session_state["orders_df"]) == 20
    assert any("FICTIVES" in t for t in texts(at.info))


def test_bad_data_shows_line_errors_and_does_not_crash():
    orders = pd.DataFrame({"client": ["A", "B"], "address": ["x", "y"],
                           "lat": ["35.8", ""], "lon": ["10.6", "10.6"],
                           "weight_kg": ["50", "40"]}).astype(object)
    fleet = pd.DataFrame([{"kind": "standard", "capacity_kg": 500}])
    at = new_app(orders_df=orders, vehicles_base=fleet).run()
    assert not at.exception, texts(at.exception)
    assert any("problème(s) détecté(s)" in t for t in texts(at.error))
