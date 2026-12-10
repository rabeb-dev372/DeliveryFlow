"""DeliveryFlow : planification et suivi des tournées pour sociétés de transport.

L'application démarre VIDE : le responsable importe ses ordres de transport et sa flotte
(CSV ou Excel). Les adresses sans coordonnées sont localisées automatiquement.

Lancer :  streamlit run app.py
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from core import kpi
from core.baseline import NAIVE_NAME, NN_NAME, naive_plan, nearest_neighbor_plan
from core.geocode import Geocoder, GeocodingUnavailable, geocode_orders_df
from core.loader import build_instance
from core.mapview import build_map
from core.models import DEFAULT_DEPOT, Depot, hhmm
from core.solver import SOLVER_NAME, solve
from core.templates import (ORDER_COLUMNS_HELP, ORDERS_TEMPLATE_CSV, VEHICLE_COLUMNS_HELP,
                            VEHICLES_TEMPLATE_CSV)
from core.tracking import STATUS_LABELS, InvalidTransition, TrackingDB
from core.validation import normalize_order_columns, normalize_vehicle_columns, read_table_safely
from data.generate import default_fleet_df, generate_orders_df

st.set_page_config(page_title="DeliveryFlow", page_icon="🚚", layout="wide")
ss = st.session_state

VEH_COLS = ["vehicle_id", "name", "kind", "capacity_kg", "cost_per_km", "driver_day_cost",
            "max_hours"]


def empty_vehicles() -> pd.DataFrame:
    return pd.DataFrame({
        "vehicle_id": pd.Series(dtype="object"), "name": pd.Series(dtype="object"),
        "kind": pd.Series(dtype="object"), "capacity_kg": pd.Series(dtype="float"),
        "cost_per_km": pd.Series(dtype="float"), "driver_day_cost": pd.Series(dtype="float"),
        "max_hours": pd.Series(dtype="float")})


STATE_DEFAULTS = {
    "orders_df": pd.DataFrame(), "vehicles_base": empty_vehicles(),
    "vehicles_df": empty_vehicles(), "load_messages": [], "info_messages": [],
    "veh_version": 0, "plans": {}, "db": None, "company_id": 1, "plan_sig": None, "plan_inst": None,
    "depot_lat": DEFAULT_DEPOT.lat, "depot_lon": DEFAULT_DEPOT.lon,
    "depot_name": "Dépôt", "depot_addr": "", "depot_msg": None,
}
for _k, _v in STATE_DEFAULTS.items():
    if _k not in ss:
        ss[_k] = _v


@st.cache_resource
def get_geocoder() -> Geocoder:
    return Geocoder(cache_path=Path.home() / ".deliveryflow" / "geocache.json")


def reset_results() -> None:
    ss.plans, ss.db, ss.company_id, ss.plan_sig, ss.plan_inst = {}, None, 1, None, None


def load_demo(n: int, seed: int) -> None:
    ss.orders_df = generate_orders_df(n, seed)
    ss.vehicles_base = default_fleet_df(n)
    ss.veh_version += 1
    ss.load_messages = []
    ss.info_messages = ["Mode démonstration : données FICTIVES générées par le programme."]
    reset_results()


def import_files(orders_file, vehicles_file, use_geo: bool) -> None:
    """Lit les fichiers du responsable. Ne plante jamais : tout problème devient un message."""
    msgs: list[str] = []
    infos: list[str] = []
    if vehicles_file is not None:
        df, m = read_table_safely(vehicles_file.getvalue(), vehicles_file.name)
        msgs += [f"Flotte : {x}" for x in m]
        if df is not None:
            ss.vehicles_base = normalize_vehicle_columns(df).reset_index(drop=True)
            ss.veh_version += 1
            infos.append(f"Flotte : {len(df)} ligne(s) lue(s).")
    if orders_file is not None:
        df, m = read_table_safely(orders_file.getvalue(), orders_file.name)
        msgs += [f"Ordres : {x}" for x in m]
        if df is not None:
            df = normalize_order_columns(df)
            if use_geo:
                with st.spinner("Localisation des adresses (1 requête par seconde)…"):
                    df, errs, geo_infos = geocode_orders_df(df, get_geocoder())
                msgs += errs
                infos += geo_infos
            ss.orders_df = df.reset_index(drop=True)
            infos.append(f"Ordres : {len(ss.orders_df)} ligne(s) conservée(s) après lecture.")
    ss.load_messages, ss.info_messages = msgs, infos
    reset_results()


def locate_depot() -> None:
    addr = str(ss.get("depot_addr", "")).strip()
    if not addr:
        ss.depot_msg = ("warning", "Saisissez l'adresse du dépôt.")
        return
    try:
        res = get_geocoder().geocode(addr)
    except GeocodingUnavailable:
        ss.depot_msg = ("error", "Service de localisation injoignable (Internet ?). "
                                 "Saisissez latitude et longitude à la main.")
        return
    if res is None:
        ss.depot_msg = ("error", f"Adresse « {addr} » introuvable : saisissez latitude et "
                                 "longitude à la main.")
        return
    ss.depot_lat, ss.depot_lon = res.lat, res.lon
    ss.depot_msg = ("success", f"Dépôt localisé : {res.label}")


# ------------------------------------------------------------------ barre latérale
st.sidebar.title("🚚 DeliveryFlow")
st.sidebar.caption("Planification et suivi de tournées pour sociétés de transport")

st.sidebar.subheader("1. Vos données")
orders_file = st.sidebar.file_uploader("Ordres de transport (CSV ou Excel)",
                                       type=["csv", "txt", "xlsx"], key="up_orders")
vehicles_file = st.sidebar.file_uploader("Flotte de véhicules (CSV ou Excel)",
                                         type=["csv", "txt", "xlsx"], key="up_vehicles")
use_geo = st.sidebar.checkbox("Localiser automatiquement les adresses sans coordonnées "
                              "(Internet requis)", True, key="use_geo")
if st.sidebar.button("Importer les fichiers", type="primary", key="btn_import",
                     disabled=(orders_file is None and vehicles_file is None)):
    import_files(orders_file, vehicles_file, use_geo)
st.sidebar.download_button("Télécharger le modèle « ordres »", ORDERS_TEMPLATE_CSV.encode("utf-8"),
                           "ordres_modele.csv", "text/csv", key="dl_orders_tpl")
st.sidebar.download_button("Télécharger le modèle « flotte »",
                           VEHICLES_TEMPLATE_CSV.encode("utf-8"), "flotte_modele.csv",
                           "text/csv", key="dl_vehicles_tpl")
with st.sidebar.expander("Mode démonstration (données fictives, pour tests)"):
    n_demo = st.slider("Nombre d'ordres", 5, 50, 20, key="n_demo")
    seed_demo = st.number_input("Graine aléatoire", 0, 9999, 42, key="seed_demo")
    if st.button("Charger la démonstration", key="btn_demo"):
        load_demo(int(n_demo), int(seed_demo))

st.sidebar.divider()
st.sidebar.subheader("2. Hypothèses de trajet")
detour = st.sidebar.slider("Facteur de détour routier", 1.0, 2.0, 1.3, 0.05, key="detour",
                           help="Distance routière = distance à vol d'oiseau x ce facteur.")
speed_urban = st.sidebar.slider("Vitesse urbaine (km/h)", 15, 50, 30, key="speed_urban")
speed_inter = st.sidebar.slider("Vitesse interurbaine (km/h)", 30, 90, 55, key="speed_inter")
day_start_h = st.sidebar.slider("Début de journée (h)", 5, 12, 8, key="day_start")
day_end_h = st.sidebar.slider("Fin de journée (h)", 14, 23, 18, key="day_end")

st.sidebar.subheader("3. Optimisation")
objective_label = st.sidebar.selectbox("Objectif", ["Minimiser le coût", "Minimiser la distance"],
                                       key="objective")
use_tw = st.sidebar.checkbox("Respecter les créneaux des clients", True, key="use_tw")
time_limit = st.sidebar.slider("Temps de calcul max (s)", 1, 30, 5, key="time_limit")

# ------------------------------------------------------------------ onglets
tabs = st.tabs(["📦 Ordres", "🚛 Flotte et dépôt", "🧮 Planification", "🗺️ Carte", "📍 Suivi",
                "📊 Indicateurs"])

# La flotte et le dépôt sont lus en premier (même si leur onglet est en 2e position).
with tabs[1]:
    st.subheader("Flotte")
    st.caption("Importez votre flotte dans la barre latérale ou saisissez-la ici (ajoutez des "
               "lignes en bas du tableau). Types acceptés : standard, frigorifique. Un camion "
               "frigorifique peut transporter les produits frais ; un véhicule standard ne le "
               "peut pas. Si le coût au km ou le coût chauffeur manque, une valeur par défaut "
               "est utilisée et signalée.")
    ss.vehicles_df = st.data_editor(ss.vehicles_base, num_rows="dynamic",
                                    key=f"veh_editor_{ss.veh_version}", use_container_width=True)
    with st.expander("Colonnes attendues pour la flotte"):
        st.table(pd.DataFrame(VEHICLE_COLUMNS_HELP, columns=["Colonne", "Obligatoire", "Rôle"]))

    st.subheader("Dépôt")
    st.caption("Point de départ et de retour de tous les véhicules.")
    d1, d2 = st.columns([3, 1])
    d1.text_input("Adresse du dépôt", key="depot_addr")
    d2.button("Localiser le dépôt", key="btn_depot", on_click=locate_depot)
    if ss.depot_msg:
        getattr(st, ss.depot_msg[0])(ss.depot_msg[1])
    c1, c2, c3 = st.columns(3)
    c1.number_input("Latitude", key="depot_lat", format="%.5f")
    c2.number_input("Longitude", key="depot_lon", format="%.5f")
    c3.text_input("Nom du dépôt", key="depot_name")
    if (ss.depot_lat, ss.depot_lon) == (DEFAULT_DEPOT.lat, DEFAULT_DEPOT.lon):
        st.warning("Le dépôt est encore à la position par défaut (Sousse centre) : saisissez "
                   "l'adresse réelle de la société.")

depot = Depot(str(ss.depot_name), float(ss.depot_lat), float(ss.depot_lon))
inst, errors, warnings = build_instance(
    ss.orders_df, ss.vehicles_df, depot, day_start=int(day_start_h) * 60,
    day_end=int(day_end_h) * 60, detour=detour, speed_urban=speed_urban,
    speed_inter=speed_inter)
has_orders = len(ss.orders_df) > 0
sig = hash((ss.orders_df.to_csv(index=False), ss.vehicles_df.to_csv(index=False),
            depot, day_start_h, day_end_h, detour, speed_urban, speed_inter,
            objective_label, use_tw, time_limit))
stale = bool(ss.get("plans")) and ss.get("plan_sig") != sig

# ---- Ordres
with tabs[0]:
    st.subheader("Ordres de transport")
    for m in ss.load_messages:
        st.warning(m)
    for m in ss.info_messages:
        st.info(m)
    if not has_orders:
        st.markdown(
            "**Pour commencer**\n\n"
            "1. Téléchargez les deux modèles dans la barre latérale (ordres et flotte).\n"
            "2. Remplissez-les avec vos véhicules et vos ordres de transport du jour, au "
            "format CSV ou Excel. Les lignes « EXEMPLE » sont à supprimer.\n"
            "3. Importez-les : les adresses sans coordonnées GPS sont localisées "
            "automatiquement.\n"
            "4. Réglez l'adresse du dépôt (onglet « Flotte et dépôt »), puis calculez les "
            "tournées.")
        st.caption("Colonnes attendues pour les ordres :")
        st.table(pd.DataFrame(ORDER_COLUMNS_HELP, columns=["Colonne", "Obligatoire", "Rôle"]))
    else:
        if errors:
            st.error(f"{len(errors)} problème(s) détecté(s) : les lignes concernées sont "
                     "ignorées, les autres sont conservées.")
            with st.expander("Voir le détail", expanded=True):
                for e in errors:
                    st.write("• " + e)
        for w in warnings[:6]:
            st.info(w)
        total_w = sum(o.weight_kg for o in inst.orders)
        fresh_w = sum(o.weight_kg for o in inst.orders if o.goods_type == "frais")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Ordres valides", len(inst.orders))
        m2.metric("Clients expéditeurs", len({o.client for o in inst.orders}))
        m3.metric("Poids total (kg)", f"{total_w:,.0f}")
        m4.metric("Capacité de la flotte (kg)",
                  f"{sum(v.capacity_kg for v in inst.vehicles):,.0f}")
        if inst.orders:
            src = {}
            if {"order_id", "coord_source"} <= set(ss.orders_df.columns):
                src = dict(zip(ss.orders_df["order_id"].astype(str),
                               ss.orders_df["coord_source"]))
            st.dataframe(pd.DataFrame([{
                "ID": o.order_id, "Client": o.client, "Adresse": o.address,
                "Poids (kg)": o.weight_kg, "Marchandise": o.goods_type,
                "Créneau": f"{hhmm(o.tw_start)}-{hhmm(o.tw_end)}",
                "Service (min)": o.service_min, "Prix (TND)": o.price_tnd,
                "Coordonnées": src.get(o.order_id) or "fournies",
            } for o in inst.orders]), use_container_width=True, hide_index=True)
            st.caption("Les coordonnées « géocodées » viennent d'une localisation automatique : "
                       "vérifiez-les dans l'onglet Carte.")
            export = ss.orders_df.drop(columns=[c for c in ("source_line",)
                                                if c in ss.orders_df.columns])
            st.download_button("Télécharger les ordres (CSV)",
                               export.to_csv(index=False).encode("utf-8"),
                               "ordres.csv", "text/csv")
        if fresh_w and not any(v.kind == "frigorifique" for v in inst.vehicles):
            st.warning("Des produits frais sont à livrer mais aucun véhicule frigorifique "
                       "n'existe.")

# ---- Planification
with tabs[2]:
    st.subheader("Calcul des tournées")
    st.write("Trois méthodes sont comparées sur les mêmes données : **naïf** (ordre du fichier), "
             "**plus proche voisin** (ce qu'un chauffeur ferait de tête) et **optimisé** "
             "(OR-Tools).")
    if not inst.orders or not inst.vehicles:
        st.info("Importez d'abord vos ordres de transport et votre flotte "
                "(barre latérale, ou onglet « Flotte et dépôt »).")
    elif st.button("Calculer les tournées", type="primary", key="btn_plan"):
        with st.spinner("Optimisation en cours…"):
            ss.plans = {
                NAIVE_NAME: naive_plan(inst),
                NN_NAME: nearest_neighbor_plan(inst),
                SOLVER_NAME: solve(inst, "cost" if objective_label.endswith("coût") else "distance",
                                   time_limit, use_tw),
            }
            ss.plan_sig, ss.plan_inst = sig, inst
            ss.db = TrackingDB()
            ss.company_id = ss.db.ensure_default_company()
            ss.db.load_instance(ss.company_id, inst)
        stale = False
    if stale:
        st.warning("Les données ou paramètres ont changé depuis le dernier calcul : "
                   "relancez « Calculer les tournées ».")
    if ss.get("plans"):
        pinst = ss.plan_inst
        st.dataframe(kpi.compare_table(ss.plans, pinst), use_container_width=True,
                     hide_index=True)
        s = {k: kpi.summarize(p, pinst) for k, p in ss.plans.items()}
        opt, nn, nv = s[SOLVER_NAME], s[NN_NAME], s[NAIVE_NAME]
        g1, g2, g3 = st.columns(3)
        g1.metric("Coût par commande vs naïf",
                  f"{kpi.gain_pct(nv['cost_per_order'], opt['cost_per_order']):.1f} %")
        g2.metric("Coût par commande vs plus proche voisin",
                  f"{kpi.gain_pct(nn['cost_per_order'], opt['cost_per_order']):.1f} %")
        g3.metric("Rentabilité de la journée (optimisé)", f"{opt['profit_tnd']:.0f} TND")
        st.caption("Gains calculés par commande servie. Distances estimées (vol d'oiseau x "
                   "facteur de détour), pas des itinéraires routiers.")
        dropped = ss.plans[SOLVER_NAME].dropped
        if dropped:
            st.warning("Commandes non servies par l'optimisation : " + ", ".join(dropped)
                       + " (capacité, créneau ou compatibilité impossibles).")
        st.bar_chart(pd.DataFrame({"Coût (TND)": {k: v["cost_tnd"] for k, v in s.items()}}))
        with st.expander("Feuille de route détaillée (optimisé)"):
            st.dataframe(kpi.stops_table(ss.plans[SOLVER_NAME], pinst),
                         use_container_width=True, hide_index=True)

# ---- Carte
with tabs[3]:
    st.subheader("Carte des tournées")
    if ss.get("plans"):
        choice = st.selectbox("Plan à afficher", list(ss.plans), index=len(ss.plans) - 1)
        fmap = build_map(ss.plan_inst, ss.plans[choice])
    else:
        st.info("Voici les ordres importés et le dépôt. Calculez les tournées pour voir les "
                "itinéraires.")
        fmap = build_map(inst)
    components.html(fmap.get_root().render(), height=600)
    st.caption("Les segments sont des lignes droites entre arrêts (pas le tracé routier réel). "
               "Vérifiez que les points « géocodés » tombent au bon endroit.")

# ---- Suivi
with tabs[4]:
    st.subheader("Suivi des livraisons et preuve de livraison")
    if not ss.get("plans"):
        st.info("Calculez d'abord les tournées.")
    else:
        db, cid, opt_plan = ss.db, ss.company_id, ss.plans[SOLVER_NAME]
        a, b = st.columns(2)
        if a.button("Enregistrer le plan optimisé (statut « planifiée »)", key="btn_save"):
            db.save_plan(cid, opt_plan, dt.date.today())
            st.success(f"{db.mark_planned(cid, opt_plan)} commande(s) planifiée(s).")
        fail_p = b.slider("Probabilité d'échec simulée", 0.0, 0.5, 0.1, 0.05, key="fail_p")
        if b.button("Simuler la journée de livraison", key="btn_sim"):
            res = db.simulate_execution(cid, opt_plan, dt.date.today(), fail_p, seed=1)
            st.success(f"Simulation : {res['livree']} livrée(s), {res['echec']} échec(s).")
        counts = db.counts(cid)
        cols = st.columns(len(counts))
        for col, (k, v) in zip(cols, counts.items()):
            col.metric(STATUS_LABELS[k], v)
        statuses = db.statuses(cid)
        st.dataframe(statuses.assign(status=statuses["status"].map(STATUS_LABELS)),
                     use_container_width=True, hide_index=True)

        st.markdown("**Changer un statut à la main**")
        oid = st.selectbox("Commande", statuses["order_id"].tolist(), key="sel_order")
        nxt = db.allowed_next(cid, oid)
        c1, c2, c3 = st.columns([2, 2, 1])
        c1.write(f"Statut actuel : **{STATUS_LABELS[db.status(cid, oid)]}**")
        if nxt:
            new_status = c2.selectbox("Nouveau statut", nxt,
                                      format_func=lambda x: STATUS_LABELS[x], key="sel_new")
            note = st.text_input("Motif / remarque (facultatif)", key="note")
            if c3.button("Appliquer", key="btn_apply"):
                try:
                    db.transition(cid, oid, new_status, note)
                    st.rerun()
                except InvalidTransition as exc:
                    st.error(str(exc))
        else:
            c2.info("Statut final : aucune transition possible.")
        st.markdown("**Historique horodaté de la commande**")
        st.dataframe(db.history(cid, oid), use_container_width=True, hide_index=True)
        proof = db.delivery_proof(cid)
        if not proof.empty:
            st.download_button("Télécharger les preuves de livraison (CSV)",
                               proof.to_csv(index=False).encode("utf-8"),
                               "preuves_livraison.csv", "text/csv")

# ---- Indicateurs
with tabs[5]:
    st.subheader("Indicateurs du transporteur")
    if not ss.get("plans"):
        st.info("Calculez d'abord les tournées.")
    else:
        choice = st.selectbox("Plan", list(ss.plans), index=len(ss.plans) - 1, key="kpi_plan")
        sm = kpi.summarize(ss.plans[choice], ss.plan_inst)
        r1 = st.columns(4)
        r1[0].metric("Distance totale", f"{sm['km']:.1f} km")
        r1[1].metric("Coût de la journée", f"{sm['cost_tnd']:.0f} TND")
        r1[2].metric("Rentabilité", f"{sm['profit_tnd']:.0f} TND",
                     f"marge {sm['margin_pct']:.0f} %")
        r1[3].metric("Coût au km", f"{sm['cost_per_km']:.2f} TND")
        r2 = st.columns(4)
        r2[0].metric("Remplissage moyen", f"{sm['avg_fill_pct']:.0f} %")
        r2[1].metric("Livraisons à l'heure", f"{sm['on_time_pct']:.0f} %")
        r2[2].metric("Commandes servies", f"{sm['served']}/{sm['orders']}")
        r2[3].metric("Véhicules utilisés", sm["vehicles_used"])
        rt = kpi.route_table(ss.plans[choice], ss.plan_inst)
        st.dataframe(rt, use_container_width=True, hide_index=True)
        if not rt.empty:
            st.bar_chart(rt.set_index("Véhicule")[["Coût (TND)", "Revenu (TND)"]])
        if ss.db is not None:
            c = ss.db.counts(ss.company_id)
            done = c["livree"] + c["echec"]
            if done:
                st.metric("Taux de livraison réussie (suivi)", f"{100 * c['livree'] / done:.0f} %")
