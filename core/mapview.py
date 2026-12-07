"""Carte Folium des tournées (OpenStreetMap).

Les segments sont tracés en ligne droite entre les arrêts : ce n'est PAS le tracé
routier réel. Les distances calculées incluent un facteur de détour (hypothèse).
"""
from __future__ import annotations

import html

import folium

from .evaluate import Plan
from .models import Instance, hhmm

PALETTE = ["#1f77b4", "#d62728", "#2ca02c", "#ff7f0e", "#9467bd", "#8c564b", "#e377c2",
           "#17becf"]


def build_map(inst: Instance, plan: Plan | None = None) -> folium.Map:
    fmap = folium.Map(location=[inst.depot.lat, inst.depot.lon], zoom_start=11,
                      tiles="OpenStreetMap", control_scale=True)
    folium.Marker([inst.depot.lat, inst.depot.lon], tooltip=html.escape(inst.depot.name),
                  icon=folium.Icon(color="black", icon="home", prefix="fa")).add_to(fmap)

    lats = [inst.depot.lat] + [o.lat for o in inst.orders]
    lons = [inst.depot.lon] + [o.lon for o in inst.orders]
    if inst.orders:
        fmap.fit_bounds([[min(lats), min(lons)], [max(lats), max(lons)]])

    routed: set[str] = set()
    if plan is not None:
        for k, route in enumerate(plan.routes):
            if not route.order_ids:
                continue
            color = PALETTE[k % len(PALETTE)]
            group = folium.FeatureGroup(
                name=f"{route.vehicle_name} ({len(route.order_ids)} arrêts, {route.km:.0f} km)")
            pts = [[inst.depot.lat, inst.depot.lon]]
            for n, stop in enumerate(route.stops, start=1):
                o = inst.order(stop.order_id)
                routed.add(o.order_id)
                pts.append([o.lat, o.lon])
                tip = (f"<b>{n}. {html.escape(o.order_id)}</b> - {html.escape(o.client)}<br>"
                       f"{html.escape(o.address)}<br>{o.weight_kg:g} kg ({o.goods_type})<br>"
                       f"Créneau {hhmm(o.tw_start)}-{hhmm(o.tw_end)}<br>"
                       f"Arrivée prévue {hhmm(stop.arrival)}")
                badge = (f'<div style="background:{color};color:#fff;border-radius:50%;'
                         'width:24px;height:24px;line-height:24px;text-align:center;'
                         'font-weight:bold;font-size:12px;border:2px solid #fff;'
                         f'box-shadow:0 0 3px #333">{n}</div>')
                folium.Marker([o.lat, o.lon], tooltip=tip,
                              icon=folium.DivIcon(html=badge, icon_size=(24, 24),
                                                  icon_anchor=(12, 12))).add_to(group)
            pts.append([inst.depot.lat, inst.depot.lon])
            folium.PolyLine(pts, color=color, weight=4, opacity=0.75).add_to(group)
            group.add_to(fmap)
        if len(plan.routes) > 1:
            folium.LayerControl(collapsed=False).add_to(fmap)

    for o in inst.orders:
        if o.order_id in routed:
            continue
        label = "non servie" if plan is not None else o.goods_type
        color = "#7f7f7f" if plan is not None else ("#1f77b4" if o.goods_type == "frais" else "#555")
        folium.CircleMarker(
            [o.lat, o.lon], radius=6, color=color, fill=True, fill_opacity=0.8,
            tooltip=html.escape(f"{o.order_id} - {o.client} ({label}, {o.weight_kg:g} kg)"),
        ).add_to(fmap)
    return fmap
