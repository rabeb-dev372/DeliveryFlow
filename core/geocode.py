"""Localisation des adresses (OpenStreetMap Nominatim) avec cache local.

Un responsable de société de transport connaît des ADRESSES, rarement des coordonnées GPS.
Les adresses sans latitude/longitude sont donc localisées automatiquement.

Politique d'usage de Nominatim (service gratuit) : au plus 1 requête par seconde, un
User-Agent identifiable, résultats mis en cache. Convient à quelques centaines d'adresses
par jour ; au-delà, il faut un fournisseur de géocodage payant.

Limites à connaître :
  - une adresse approximative (« près de la pharmacie… ») peut ne pas être trouvée ou être
    placée au mauvais endroit : les positions trouvées doivent être vérifiées sur la carte ;
  - sans connexion Internet, aucune adresse n'est localisée (les lignes concernées sont
    signalées, jamais devinées).
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .validation import TUNISIA_BBOX, _clean, _normalize_columns

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "DeliveryFlow-POC-ENISo/1.0 (projet universitaire, usage modere)"


class GeocodingUnavailable(RuntimeError):
    """Service injoignable (pas d'Internet, délai dépassé, refus)."""


@dataclass(frozen=True)
class GeoResult:
    lat: float
    lon: float
    label: str


def nominatim_fetch(url: str, timeout: float = 10.0) -> list:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                               "Accept-Language": "fr"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise GeocodingUnavailable(str(exc)) from exc


class Geocoder:
    def __init__(self, cache_path=None, fetch=nominatim_fetch, min_interval: float = 1.1,
                 sleep=time.sleep, clock=time.monotonic, bbox: tuple = TUNISIA_BBOX) -> None:
        self.cache_path = Path(cache_path) if cache_path else None
        self.fetch, self.min_interval = fetch, min_interval
        self._sleep, self._clock, self.bbox = sleep, clock, bbox
        self._last_call: float | None = None
        self.cache: dict = {}
        if self.cache_path and self.cache_path.exists():
            try:
                self.cache = json.loads(self.cache_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self.cache = {}

    @staticmethod
    def _key(address: str) -> str:
        return " ".join(address.lower().split())

    @staticmethod
    def _query(address: str) -> str:
        a = " ".join(address.split())
        return a if "tunis" in a.lower() else a + ", Tunisie"

    def _throttle(self) -> None:
        if self._last_call is not None:
            wait = self.min_interval - (self._clock() - self._last_call)
            if wait > 0:
                self._sleep(wait)
        self._last_call = self._clock()

    def _save(self) -> None:
        if not self.cache_path:
            return
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_text(json.dumps(self.cache, ensure_ascii=False),
                                       encoding="utf-8")
        except OSError:
            pass  # le cache est un confort, jamais une obligation

    def geocode(self, address: str) -> GeoResult | None:
        """GeoResult, ou None si l'adresse est introuvable. Lève GeocodingUnavailable
        si le service est injoignable (rien n'est alors mis en cache)."""
        key = self._key(address)
        if key in self.cache:
            hit = self.cache[key]
            return None if hit is None else GeoResult(**hit)
        self._throttle()
        params = urllib.parse.urlencode({"q": self._query(address), "format": "jsonv2",
                                         "limit": 1, "countrycodes": "tn"})
        data = self.fetch(f"{NOMINATIM_URL}?{params}")
        result = None
        if data:
            try:
                lat, lon = float(data[0]["lat"]), float(data[0]["lon"])
                label = str(data[0].get("display_name", ""))
            except (KeyError, TypeError, ValueError):
                lat = lon = None
            if (lat is not None and self.bbox[0] <= lat <= self.bbox[1]
                    and self.bbox[2] <= lon <= self.bbox[3]):
                result = GeoResult(lat, lon, label)
        self.cache[key] = (None if result is None else
                           {"lat": result.lat, "lon": result.lon, "label": result.label})
        self._save()
        return result


def geocode_orders_df(df: pd.DataFrame, geocoder: Geocoder):
    """Complète lat/lon des lignes qui n'ont qu'une adresse.

    Retourne (tableau, erreurs, infos). Une colonne `coord_source` indique
    « fournie » ou « géocodée ». Les lignes dont l'adresse est introuvable (ou dont le
    service est injoignable) sont retirées et signalées : aucune coordonnée n'est inventée.
    """
    out = _normalize_columns(df.copy()).astype(object)
    for col in ("lat", "lon"):
        if col not in out.columns:
            out[col] = ""
    out["coord_source"] = ""
    out["source_line"] = [pos + 2 for pos in range(len(out))]   # numéro de ligne d'origine
    errors: list[str] = []
    to_drop: list = []
    n_geo = skipped = 0
    service_down = False

    for pos, idx in enumerate(out.index):
        line = pos + 2  # ligne 1 = en-tête, comme dans validation.py
        row = out.loc[idx]
        lat_v, lon_v = _clean(row["lat"]), _clean(row["lon"])
        addr = _clean(row.get("address")) if "address" in out.columns else None
        if lat_v is not None and lon_v is not None:
            out.at[idx, "coord_source"] = "fournie"
            continue
        if lat_v is not None or lon_v is not None or addr is None:
            continue  # coordonnée à moitié saisie, ou rien à localiser : la validation le signale
        if service_down:
            to_drop.append(idx)
            skipped += 1
            continue
        try:
            res = geocoder.geocode(str(addr))
        except GeocodingUnavailable:
            service_down = True
            to_drop.append(idx)
            skipped += 1
            continue
        if res is None:
            errors.append(f"Ligne {line} : adresse « {addr} » introuvable ; "
                          "renseignez latitude et longitude.")
            to_drop.append(idx)
        else:
            out.at[idx, "lat"], out.at[idx, "lon"] = res.lat, res.lon
            out.at[idx, "coord_source"] = "géocodée"
            n_geo += 1

    if service_down:
        errors.append(f"Service de localisation injoignable (Internet ?) : {skipped} adresse(s) "
                      "non localisée(s) et ignorée(s). Réessayez, ou renseignez latitude et "
                      "longitude dans le fichier.")
    out = out.drop(index=to_drop)
    infos = []
    if n_geo:
        infos.append(f"{n_geo} adresse(s) localisée(s) automatiquement (OpenStreetMap) : "
                     "vérifiez leur position sur la carte.")
    return out, errors, infos
