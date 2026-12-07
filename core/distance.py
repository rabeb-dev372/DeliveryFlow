"""Distances et temps de trajet simulés (aucun service externe).

Distance routière estimée = distance à vol d'oiseau (haversine) x facteur de détour.
Le facteur de détour (1,3 par défaut) est une HYPOTHÈSE : à valider sur quelques
trajets réels (Google Maps / OpenStreetMap) et à citer dans le rapport.
"""
from __future__ import annotations

import math

EARTH_RADIUS_M = 6_371_000


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distance à vol d'oiseau en mètres."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlam / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def road_distance_m(lat1: float, lon1: float, lat2: float, lon2: float,
                    detour: float = 1.3) -> int:
    """Distance routière estimée, en mètres ENTIERS (OR-Tools exige des entiers)."""
    return int(round(haversine_m(lat1, lon1, lat2, lon2) * detour))


def distance_matrix(points: list[tuple[float, float]], detour: float = 1.3) -> list[list[int]]:
    """Matrice symétrique des distances routières estimées (mètres)."""
    n = len(points)
    m = [[0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            d = road_distance_m(*points[i], *points[j], detour=detour)
            m[i][j] = m[j][i] = d
    return m


def travel_minutes(dist_m: int, speed_urban: float = 30.0, speed_inter: float = 55.0,
                   urban_span_m: int = 8000) -> int:
    """Temps de trajet en minutes entières (arrondi au supérieur).

    Les 8 premiers km sont parcourus à la vitesse urbaine, le reste à la vitesse
    interurbaine : le temps reste continu et croissant avec la distance.
    """
    if dist_m <= 0:
        return 0
    urban_m = min(dist_m, urban_span_m)
    inter_m = max(0, dist_m - urban_span_m)
    hours = (urban_m / 1000) / speed_urban + (inter_m / 1000) / speed_inter
    return max(1, math.ceil(round(hours * 60, 6)))   # round : évite 40.0000001 -> 41
