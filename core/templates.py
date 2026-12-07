"""Modèles de fichiers à remettre au responsable de la société de transport.

Les lignes d'exemple sont marquées « EXEMPLE » : à supprimer avant l'import de vos vraies données.
"""
from __future__ import annotations

ORDERS_TEMPLATE_CSV = (
    "order_id,client,address,lat,lon,weight_kg,goods_type,tw_start,tw_end,service_min,price_tnd\n"
    'EX001,EXEMPLE client A,"Avenue Habib Bourguiba, Sousse",,,120,standard,08:00,17:00,10,45\n'
    'EX002,EXEMPLE client B,"Rue de la République, Monastir",35.7770,10.8260,80,frais,09:00,12:00,10,60\n'
)

VEHICLES_TEMPLATE_CSV = (
    "vehicle_id,name,kind,capacity_kg,cost_per_km,driver_day_cost,max_hours\n"
    "V1,EXEMPLE fourgonnette,standard,800,0.45,45,8\n"
    "V2,EXEMPLE camion frigorifique,frigorifique,1200,0.75,50,8\n"
)

ORDER_COLUMNS_HELP = [
    ("order_id", "Non", "Numéro de commande. Généré automatiquement si la colonne est absente."),
    ("client", "Oui", "Client expéditeur qui paie le transport."),
    ("address", "Oui", "Adresse de livraison. Localisée automatiquement si lat/lon sont vides."),
    ("lat, lon", "Oui*", "Coordonnées GPS en degrés décimaux. *Vides : l'adresse est localisée."),
    ("weight_kg", "Oui", "Poids à transporter, en kg."),
    ("goods_type", "Non", "standard (par défaut) ou frais (réservé aux camions frigorifiques)."),
    ("tw_start, tw_end", "Non", "Créneau de livraison HH:MM. Par défaut : toute la journée."),
    ("service_min", "Non", "Minutes de déchargement. Par défaut : 10."),
    ("price_tnd", "Non", "Prix facturé au client en TND. Vide : rentabilité sous-estimée."),
]

VEHICLE_COLUMNS_HELP = [
    ("kind", "Oui", "standard ou frigorifique."),
    ("capacity_kg", "Oui", "Charge maximale en kg."),
    ("vehicle_id, name", "Non", "Identifiant et nom (matricule, par exemple)."),
    ("cost_per_km", "Non", "Coût au km en TND (carburant, usure). Par défaut : 0,5, signalé."),
    ("driver_day_cost", "Non", "Coût du chauffeur par jour en TND. Par défaut : 0, signalé."),
    ("max_hours", "Non", "Durée maximale de travail par jour. Par défaut : 8 h."),
]
