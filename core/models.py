"""Modèles de données de DeliveryFlow.

Toutes les heures sont des MINUTES depuis minuit (08:00 = 480).
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from .distance import distance_matrix, travel_minutes

GOODS_TYPES = ("standard", "frais")
VEHICLE_KINDS = ("standard", "frigorifique")

_TIME_RE = re.compile(r"^\s*(\d{1,2})\s*[:hH]\s*(\d{0,2})(?:\s*:\s*\d{2})?\s*$")


def parse_hhmm(value) -> int:
    """'08:30', '8h30', '8h', '08:30:00' -> minutes depuis minuit. Lève ValueError."""
    m = _TIME_RE.match(str(value))
    if not m:
        raise ValueError(f"heure invalide : {value!r}")
    hours, minutes = int(m.group(1)), int(m.group(2) or 0)
    if hours > 24 or minutes > 59 or (hours == 24 and minutes > 0):
        raise ValueError(f"heure invalide : {value!r}")
    return hours * 60 + minutes


def hhmm(minutes: float) -> str:
    """Minutes depuis minuit -> 'HH:MM'."""
    minutes = int(round(minutes))
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


@dataclass(frozen=True)
class Depot:
    name: str
    lat: float
    lon: float


# Coordonnées approximatives (à vérifier sur OpenStreetMap avant toute utilisation réelle).
DEFAULT_DEPOT = Depot("Dépôt (Sousse, coordonnées approximatives)", 35.8150, 10.6000)


@dataclass(frozen=True)
class Order:
    """Un ordre de transport : une marchandise à livrer pour le compte d'un client."""
    order_id: str
    client: str
    address: str
    lat: float
    lon: float
    weight_kg: float
    goods_type: str = "standard"      # "standard" | "frais"
    tw_start: int = 480               # début de créneau (minutes)
    tw_end: int = 1080                # fin de créneau (minutes)
    service_min: int = 10             # temps de déchargement
    price_tnd: float = 0.0            # prix facturé au client (hypothèse ou donnée d'entretien)

    @property
    def demand(self) -> int:
        """Poids entier (kg, arrondi au supérieur) pour OR-Tools."""
        return int(math.ceil(self.weight_kg))


@dataclass(frozen=True)
class Vehicle:
    vehicle_id: str
    name: str
    kind: str                         # "standard" | "frigorifique"
    capacity_kg: float
    cost_per_km: float                # TND/km (carburant + usure : hypothèse)
    driver_day_cost: float = 0.0      # TND par jour si le véhicule sort (hypothèse)
    max_hours: float = 8.0            # durée maximale de travail (départ -> retour)

    def can_carry(self, goods_type: str) -> bool:
        """Un frigorifique prend tout ; un véhicule standard ne prend pas les produits frais."""
        return self.kind == "frigorifique" or goods_type != "frais"


@dataclass
class Instance:
    """Une journée de transport : dépôt, ordres, flotte et matrices de distances/temps."""
    depot: Depot
    orders: list[Order]
    vehicles: list[Vehicle]
    day_start: int = 480
    day_end: int = 1080
    detour: float = 1.3
    speed_urban: float = 30.0
    speed_inter: float = 55.0
    dist_m: list = field(init=False, repr=False)
    travel_min: list = field(init=False, repr=False)
    order_index: dict = field(init=False, repr=False)

    def __post_init__(self) -> None:
        ids = [o.order_id for o in self.orders]
        if len(set(ids)) != len(ids):
            raise ValueError("Identifiants d'ordres dupliqués dans l'instance.")
        points = [(self.depot.lat, self.depot.lon)] + [(o.lat, o.lon) for o in self.orders]
        self.dist_m = distance_matrix(points, self.detour)
        self.travel_min = [
            [travel_minutes(d, self.speed_urban, self.speed_inter) for d in row]
            for row in self.dist_m
        ]
        # nœud 0 = dépôt ; ordre i -> nœud i + 1
        self.order_index = {o.order_id: i + 1 for i, o in enumerate(self.orders)}

    @property
    def max_capacity(self) -> float:
        return max((v.capacity_kg for v in self.vehicles), default=0.0)

    def order(self, order_id: str) -> Order:
        return self.orders[self.order_index[order_id] - 1]
