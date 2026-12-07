"""Géocodage testé avec un service SIMULÉ : aucun accès Internet nécessaire."""
import urllib.parse

import pandas as pd

from core.geocode import Geocoder, GeocodingUnavailable, geocode_orders_df
from core.validation import parse_orders

SOUSSE = {"lat": "35.8256", "lon": "10.6369", "display_name": "Avenue Habib Bourguiba, Sousse"}
PARIS = {"lat": "48.8566", "lon": "2.3522", "display_name": "Paris"}


def fake_service(table, calls):
    def fetch(url):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["q"][0]
        calls.append(q)
        return table.get(q, [])
    return fetch


def make_geocoder(table, calls, **kw):
    kw.setdefault("sleep", lambda s: None)
    kw.setdefault("min_interval", 0)
    return Geocoder(fetch=fake_service(table, calls), **kw)


def test_found_address_is_cached_whatever_its_spacing_or_case():
    calls = []
    geo = make_geocoder({"Avenue Habib Bourguiba, Sousse, Tunisie": [SOUSSE]}, calls)
    a = geo.geocode("Avenue Habib Bourguiba, Sousse")
    b = geo.geocode("  avenue  habib bourguiba,  SOUSSE ")
    assert (a.lat, a.lon) == (35.8256, 10.6369) and a == b
    assert len(calls) == 1


def test_tunisie_is_added_only_when_missing():
    calls = []
    geo = make_geocoder({}, calls)
    geo.geocode("Rue X, Sfax")
    geo.geocode("Rue Y, Tunis")
    assert calls == ["Rue X, Sfax, Tunisie", "Rue Y, Tunis"]


def test_unknown_address_returns_none_and_is_cached():
    calls = []
    geo = make_geocoder({}, calls)
    assert geo.geocode("près de la pharmacie, quelque part") is None
    assert geo.geocode("près de la pharmacie, quelque part") is None
    assert len(calls) == 1


def test_result_outside_tunisia_is_rejected():
    geo = make_geocoder({"Rue du Test, Tunisie": [PARIS]}, [])
    assert geo.geocode("Rue du Test") is None


def test_service_down_raises_and_is_not_cached():
    state = {"up": False}

    def fetch(url):
        if not state["up"]:
            raise GeocodingUnavailable("pas d'Internet")
        return [SOUSSE]

    geo = Geocoder(fetch=fetch, sleep=lambda s: None, min_interval=0)
    try:
        geo.geocode("Avenue X")
    except GeocodingUnavailable:
        pass
    else:
        raise AssertionError("l'indisponibilité du service aurait dû être signalée")
    assert geo.cache == {}
    state["up"] = True
    assert geo.geocode("Avenue X") is not None      # le retour d'Internet est pris en compte


def test_requests_are_throttled_to_respect_the_usage_policy():
    sleeps = []
    geo = Geocoder(fetch=fake_service({}, []), min_interval=1.1, sleep=sleeps.append,
                   clock=lambda: 100.0)              # l'horloge ne bouge pas
    geo.geocode("Adresse 1")
    geo.geocode("Adresse 2")
    geo.geocode("Adresse 1")                         # en cache : pas d'attente
    assert sleeps == [1.1]


def test_cache_survives_restart(tmp_path):
    path = tmp_path / "cache" / "geo.json"
    make_geocoder({"Avenue Habib Bourguiba, Sousse, Tunisie": [SOUSSE]}, [],
                  cache_path=path).geocode("Avenue Habib Bourguiba, Sousse")
    calls = []
    again = make_geocoder({}, calls, cache_path=path)
    assert again.geocode("Avenue Habib Bourguiba, Sousse").lat == 35.8256
    assert calls == []


def orders(rows):
    return pd.DataFrame(rows, columns=["order_id", "client", "address", "lat", "lon",
                                       "weight_kg"]).astype(object)


def test_only_rows_without_coordinates_are_geocoded():
    calls = []
    geo = make_geocoder({"Avenue Habib Bourguiba, Sousse, Tunisie": [SOUSSE]}, calls)
    df = orders([["A", "C", "Rue donnée", 35.7, 10.5, 50],
                 ["B", "C", "Avenue Habib Bourguiba, Sousse", "", "", 60],
                 ["C", "C", "Rue introuvable", "", "", 70]])
    out, errors, infos = geocode_orders_df(df, geo)
    assert list(out["order_id"]) == ["A", "B"]
    assert list(out["coord_source"]) == ["fournie", "géocodée"]
    assert out.loc[1, "lat"] == 35.8256
    assert len(errors) == 1 and errors[0].startswith("Ligne 4") and "introuvable" in errors[0]
    assert len(infos) == 1 and "1 adresse" in infos[0]
    assert len(calls) == 2                            # la ligne A n'a pas été envoyée


def test_service_down_is_reported_once_and_stops_further_calls():
    calls = []

    def fetch(url):
        calls.append(url)
        raise GeocodingUnavailable("hors ligne")

    geo = Geocoder(fetch=fetch, sleep=lambda s: None, min_interval=0)
    df = orders([["A", "C", "Rue 1", "", "", 50], ["B", "C", "Rue 2", "", "", 60],
                 ["C", "C", "Rue 3", "", "", 70]])
    out, errors, _ = geocode_orders_df(df, geo)
    assert len(calls) == 1                            # pas de 3 délais d'attente
    assert len(out) == 0
    assert len(errors) == 1 and "3 adresse(s)" in errors[0] and "injoignable" in errors[0]


def test_original_line_numbers_are_kept_in_later_validation_errors():
    geo = make_geocoder({"Avenue Habib Bourguiba, Sousse, Tunisie": [SOUSSE]}, [])
    df = orders([["A", "C", "Rue introuvable", "", "", 50],              # ligne 2, retirée
                 ["B", "C", "Avenue Habib Bourguiba, Sousse", "", "", -5]])  # ligne 3
    out, _, _ = geocode_orders_df(df, geo)
    res = parse_orders(out)
    assert res.orders == [] and res.errors[0].startswith("Ligne 3") and "poids" in res.errors[0]


def test_half_filled_coordinates_are_left_to_the_validation():
    geo = make_geocoder({}, [])
    df = orders([["A", "C", "Rue 1", 35.8, "", 50]])
    out, errors, _ = geocode_orders_df(df, geo)
    assert errors == [] and len(out) == 1
    assert "longitude manquante" in parse_orders(out).errors[0]
