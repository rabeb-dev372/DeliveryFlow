# DeliveryFlow : planification de tournées pour sociétés de transport

Projet IA2 (ENISo) : étude business + preuve de concept (POC).
Outil web léger (Streamlit) qui répartit les ordres de transport du jour entre des
véhicules de types différents, calcule l'ordre de passage, affiche les tournées sur une
carte, suit les statuts de livraison (preuve horodatée) et calcule la rentabilité.

**L'application démarre vide : le responsable de la société importe ses vraies données**
(ordres de transport et flotte, au format CSV ou Excel). Un mode démonstration avec des
données fictives existe, replié dans la barre latérale, uniquement pour les tests.

> Ce POC n'est pas un produit prêt pour la production. Les distances sont estimées, pas des
> itinéraires routiers (voir « Hypothèses et limites »).

## Installation (Windows / Linux / macOS)

```bash
python3 -m venv venv
source venv/bin/activate            # Windows : venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

Python 3.10 à 3.13. L'application s'ouvre dans le navigateur (http://localhost:8501).

## Utilisation avec les données du responsable

1. Dans la barre latérale, téléchargez les deux **modèles** : `ordres_modele.csv` et
   `flotte_modele.csv` (aussi dans `data/templates/`). Les lignes « EXEMPLE » sont à supprimer.
2. Le responsable les remplit (CSV, ou Excel .xlsx avec la même première ligne d'en-têtes).
3. **Importer les fichiers** : les erreurs s'affichent ligne par ligne
   (« Ligne 7 : latitude manquante »), les lignes valides sont conservées.
4. Onglet **Flotte et dépôt** : vérifier les véhicules (modifiables dans le tableau) et saisir
   l'adresse du dépôt, puis « Localiser le dépôt ».
5. Onglet **Planification** : « Calculer les tournées », puis Carte, Suivi et Indicateurs.

### Fichier des ordres de transport

| Colonne | Obligatoire | Rôle |
| --- | --- | --- |
| client | oui | Client expéditeur |
| address | oui | Adresse de livraison |
| lat, lon | oui, mais peuvent être vides | Coordonnées GPS. Vides : l'adresse est localisée automatiquement |
| weight_kg | oui | Poids en kg |
| order_id | non | Numéro de commande (CMD001… généré si absent) |
| goods_type | non | `standard` (défaut) ou `frais` (réservé aux frigorifiques) |
| tw_start, tw_end | non | Créneau HH:MM (défaut : toute la journée) |
| service_min | non | Minutes de déchargement (défaut 10) |
| price_tnd | non | Prix facturé au client. Vide : rentabilité sous-estimée |

Les en-têtes en français courants sont reconnus (Adresse, Latitude, Poids, Début, Fin, Prix…).

### Fichier de la flotte

| Colonne | Obligatoire | Rôle |
| --- | --- | --- |
| kind | oui | `standard` ou `frigorifique` |
| capacity_kg | oui | Charge maximale en kg |
| vehicle_id, name | non | Matricule et nom |
| cost_per_km | non | Coût au km en TND (défaut 0,5, **signalé**) |
| driver_day_cost | non | Coût du chauffeur par jour en TND (défaut 0, **signalé**) |
| max_hours | non | Durée maximale de travail (défaut 8 h, signalé) |

Toute valeur par défaut utilisée est affichée dans un avertissement : les coûts réels doivent
venir du responsable, sinon la rentabilité calculée n'a pas de sens.

### Localisation automatique des adresses

Un responsable connaît des adresses, rarement des coordonnées GPS. Les lignes sans lat/lon sont
localisées avec OpenStreetMap (Nominatim) : 1 requête par seconde, résultats gardés en cache
dans `~/.deliveryflow/geocache.json`. Points d'attention :

- **Internet est nécessaire.** Sinon les lignes concernées sont signalées et ignorées ; aucune
  coordonnée n'est jamais inventée.
- Une adresse approximative (« près de la pharmacie… ») peut être introuvable ou mal placée :
  **vérifiez les points « géocodés » dans l'onglet Carte**, ou renseignez lat/lon dans le fichier.
- Usage modéré (quelques centaines d'adresses par jour) ; au-delà, un service payant est requis.

## Ce que le solveur (OR-Tools) respecte

Capacité de chaque véhicule · produits frais uniquement en frigorifique · créneaux horaires
des clients · durée maximale de travail · commandes impossibles à servir listées
(pas de plantage). Objectif : minimiser le coût (km x coût au km + coût chauffeur).

## Tests et mesures

```bash
python -m pytest -q            # tests : normal, erreur, limite, propriétés, import, interface
python bench.py --seeds 30 --sizes 10 20 40 --time-limit 2
```

`bench.py` utilise des données simulées (`data/generate.py`) : il mesure la méthode, pas une
performance réelle. Il écrit `bench_summary.md`, `bench_results.csv` et `bench_gain.png`.
Le géocodage est testé avec un service simulé : il n'a pas été exécuté contre le vrai service
OpenStreetMap dans l'environnement de développement.

## Structure

```
app.py              interface Streamlit (6 onglets)
core/               logique métier, testable sans interface
  validation.py (CSV/Excel, erreurs par ligne)  geocode.py (adresses -> coordonnées)
  models.py  distance.py  loader.py  templates.py
  evaluate.py (horaires, coûts)  solver.py (OR-Tools)  baseline.py (naïf, plus proche voisin)
  kpi.py  tracking.py (SQLite, statuts, preuves)  mapview.py (Folium)
data/templates/     modèles de fichiers à remettre au responsable
data/generate.py    données fictives (tests et benchmark uniquement)
bench.py  tests/
```

## Hypothèses et limites (à citer dans le rapport)

- Distance routière = distance à vol d'oiseau x **facteur de détour 1,3** (réglable). À valider
  sur quelques trajets réels (Google Maps / OSM). Un service d'itinéraires routiers
  (OSRM, par exemple) donnerait des distances réelles : non inclus.
- Vitesses : 30 km/h en ville (8 premiers km) puis 55 km/h ; temps de service par arrêt.
- Pas de GPS temps réel, de facturation, de comptes utilisateurs, de signature ni de photo.
- Les tracés sur la carte sont des lignes droites entre arrêts.
- Le gain de l'optimisation vient à la fois d'un trajet plus court et d'un meilleur
  regroupement (moins de véhicules sortis donc moins de coûts chauffeur). Mesuré sur des
  données simulées, il démontre la méthode et non une performance réelle.
- Données personnelles : les fichiers restent sur l'ordinateur qui exécute l'application ; seules
  les adresses sont envoyées au service de localisation, si cette option est cochée.

## Interface web Next.js + API FastAPI (option B)

En plus de l'interface Streamlit, le dossier `frontend/` contient une interface Next.js
(générée avec v0) qui parle à l'API `api.py` (FastAPI) ; le noyau `core/` est réutilisé tel quel.

```bash
# terminal 1 : API (http://127.0.0.1:8000, docs interactives sur /docs)
pip install -r requirements.txt
DELIVERYFLOW_DEPOT=35.815,10.600 uvicorn api:app --port 8000     # dépôt facultatif
# terminal 2 : interface (http://localhost:3000)
cd frontend && npm install --legacy-peer-deps && npm run dev
```

Routes : `GET/POST /api/orders` (POST remplace la liste), `PATCH /api/orders/{id}/status`,
`POST /api/optimize`, `GET /api/proof` (preuves de livraison horodatées).
`DELIVERYFLOW_DB=chemin.db` rend les données persistantes (sinon en mémoire).

Limites propres à cette interface : flotte homogène (nombre, capacité, coût/km), pas de
produits frais, de créneaux horaires ni de coût chauffeur (valeurs par défaut signalées dans
`warnings`) ; import CSV avec coordonnées lat/lon obligatoires (pas de géocodage d'adresses) ;
seules les commandes « En attente » sont planifiées ; une commande livrée est définitive.
Sans adresse de dépôt, le centre des livraisons sert de point de départ (avertissement).
Modification du front généré : la carte Leaflet est chargée côté navigateur uniquement
(`next/dynamic`, `ssr: false`), sinon `next build` échoue (« window is not defined »).
