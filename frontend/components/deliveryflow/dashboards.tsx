"use client"

import { useCallback, useEffect, useMemo, useState } from "react"
import { ArrowDownRight, ArrowUpRight, Check, Clock3, MapPin, Package, Route as RouteIcon, Truck, X } from "lucide-react"
import {
  apiService,
  type AuthUser,
  type DepotCoords,
  type FleetVehicle,
  type OptimizationResult,
  type Order,
  type OrderStatus,
  type VehicleRoute,
} from "@/services/api-service"
import { AddVehicleCard } from "./add-vehicle-card"
import { AddDriverCard } from "./add-driver-card"
import dynamic from "next/dynamic"

const RouteMap = dynamic(() => import("./route-map").then((m) => m.RouteMap), {
  ssr: false,
  loading: () => (
    <div className="route-map">
      <div className="map-empty">Chargement de la carte…</div>
    </div>
  ),
})

const colors = ["#2563EB", "#10B981", "#F59E0B", "#8B5CF6", "#EF4444", "#0891B2"]
const money = (value: number) => new Intl.NumberFormat("fr-TN", { maximumFractionDigits: 2 }).format(value)

const CITY_PRESETS: Array<{ label: string; lat: number; lon: number }> = [
  { label: "Sousse", lat: 35.8256, lon: 10.6369 },
  { label: "Monastir", lat: 35.7643, lon: 10.8113 },
  { label: "Tunis", lat: 36.8065, lon: 10.1815 },
]

export function ManagerDashboard({
  result,
  orders,
  currentUser,
  depot,
  onDepotChange,
  activeSection = "overview",
}: {
  result: OptimizationResult | null
  orders: Order[]
  currentUser?: AuthUser | null
  depot?: DepotCoords
  onDepotChange?: (coords: DepotCoords) => void
  activeSection?: "overview" | "routes" | "orders"
}) {
  const [vehicles, setVehicles] = useState<FleetVehicle[]>([])
  const [latInput, setLatInput] = useState<string>(String(depot?.depot_lat ?? 35.8256))
  const [lonInput, setLonInput] = useState<string>(String(depot?.depot_lon ?? 10.6369))
  const [savingDepot, setSavingDepot] = useState(false)
  const [depotFeedback, setDepotFeedback] = useState<{ type: "ok" | "err"; text: string } | null>(null)

  const loadVehicles = useCallback(async () => {
    try {
      const list = await apiService.getVehicles(currentUser?.company_id)
      setVehicles(list)
    } catch (err) {
      console.error("Erreur lors du chargement de la flotte :", err)
    }
  }, [currentUser?.company_id])

  useEffect(() => {
    void loadVehicles()
  }, [loadVehicles])

  useEffect(() => {
    if (!currentUser?.username) return
    let cancelled = false
    apiService
      .getDepot(currentUser.username, currentUser.company_id)
      .then((saved) => {
        if (cancelled) return
        if (saved.depot_lat !== null && saved.depot_lon !== null) {
          setLatInput(String(saved.depot_lat))
          setLonInput(String(saved.depot_lon))
          onDepotChange?.({ depot_lat: saved.depot_lat, depot_lon: saved.depot_lon })
        }
      })
      .catch(() => {
        // Conserve les coordonnées courantes si aucun dépôt n'est encore enregistré
      })
    return () => {
      cancelled = true
    }
  }, [currentUser?.username, currentUser?.company_id, onDepotChange])

  useEffect(() => {
    if (depot?.depot_lat !== undefined && depot?.depot_lat !== null) {
      setLatInput(String(depot.depot_lat))
    }
    if (depot?.depot_lon !== undefined && depot?.depot_lon !== null) {
      setLonInput(String(depot.depot_lon))
    }
  }, [depot?.depot_lat, depot?.depot_lon])

  const applyPreset = (lat: number, lon: number, cityName: string) => {
    setLatInput(String(lat))
    setLonInput(String(lon))
    setDepotFeedback({ type: "ok", text: `Position réglée sur ${cityName}.` })
    onDepotChange?.({ depot_lat: lat, depot_lon: lon })
  }

  const handleSaveDepot = async () => {
    const parsedLat = Number(latInput)
    const parsedLon = Number(lonInput)
    if (!Number.isFinite(parsedLat) || !Number.isFinite(parsedLon)) {
      setDepotFeedback({ type: "err", text: "Veuillez saisir une latitude et une longitude valides." })
      return
    }
    if (parsedLat < -90 || parsedLat > 90 || parsedLon < -180 || parsedLon > 180) {
      setDepotFeedback({ type: "err", text: "Coordonnées hors limites (-90..90 lat, -180..180 lon)." })
      return
    }

    onDepotChange?.({ depot_lat: parsedLat, depot_lon: parsedLon })

    if (!currentUser?.username) {
      setDepotFeedback({ type: "ok", text: "Coordonnées appliquées pour l'optimisation en cours." })
      return
    }

    setSavingDepot(true)
    setDepotFeedback(null)
    try {
      await apiService.saveDepot(currentUser.username, parsedLat, parsedLon, currentUser.company_id)
      setDepotFeedback({ type: "ok", text: "Dépôt enregistré pour votre société." })
    } catch (err) {
      setDepotFeedback({
        type: "err",
        text: err instanceof Error ? err.message : "Impossible d'enregistrer le dépôt.",
      })
    } finally {
      setSavingDepot(false)
    }
  }

  const summary = result?.summary
  const stats = [
    {
      label: "Véhicules mobilisés",
      value: summary ? String(summary.vehicles_used) : "—",
      icon: Truck,
      note: summary ? "Pour cette optimisation" : "Après optimisation",
    },
    {
      label: "Distance totale",
      value: summary ? `${money(summary.total_distance_km)} km` : "—",
      icon: RouteIcon,
      note: "Distance des tournées",
    },
    {
      label: "Revenu brut",
      value: summary ? `${money(summary.total_revenue_tnd)} TND` : "—",
      icon: ArrowUpRight,
      note: "Revenu estimé",
    },
    {
      label: "Marge nette",
      value: summary ? `${money(summary.total_net_tnd)} TND` : "—",
      icon: ArrowDownRight,
      note: "Après coûts de transport",
    },
  ]

  return (
    <div className="dashboard-content">
      <div className="stats-grid">
        {stats.map(({ label, value, icon: Icon, note }, index) => (
          <article className="stat-card" key={label}>
            <div className="stat-top">
              <span>{label}</span>
              <span className={`stat-icon stat-icon-${index}`}>
                <Icon size={17} />
              </span>
            </div>
            <strong>{value}</strong>
            <p>{note}</p>
          </article>
        ))}
      </div>

      <section className="panel depot-panel">
        <div className="panel-heading">
          <div>
            <p className="eyebrow">POINT DE DÉPART</p>
            <h2>Coordonnées du dépôt</h2>
          </div>
          <div className="city-presets">
            {CITY_PRESETS.map((city) => (
              <button
                type="button"
                key={city.label}
                className="city-preset-btn"
                onClick={() => applyPreset(city.lat, city.lon, city.label)}
              >
                {city.label}
              </button>
            ))}
          </div>
        </div>

        <div className="depot-grid">
          <label className="depot-field">
            Latitude
            <input
              type="number"
              step="any"
              value={latInput}
              onChange={(e) => setLatInput(e.target.value)}
            />
          </label>
          <label className="depot-field">
            Longitude
            <input
              type="number"
              step="any"
              value={lonInput}
              onChange={(e) => setLonInput(e.target.value)}
            />
          </label>
        </div>

        <button
          type="button"
          className="depot-save-btn"
          disabled={savingDepot}
          onClick={() => void handleSaveDepot()}
        >
          {savingDepot ? "Enregistrement…" : "Enregistrer le dépôt"}
        </button>

        {depotFeedback && (
          <p className={depotFeedback.type === "err" ? "depot-feedback-err" : "depot-feedback-ok"}>
            {depotFeedback.text}
          </p>
        )}
      </section>

      <div
        id="section-tournees"
        className={activeSection === "routes" ? "section-focus" : undefined}
      >
        <section className="panel map-panel">
          <div className="panel-heading">
            <div>
              <p className="eyebrow">VUE D’ENSEMBLE</p>
              <h2>Carte des tournées</h2>
            </div>
            {result && (
              <span className="live-chip">
                <span /> {result.routes.length} tournées
              </span>
            )}
          </div>
          <RouteMap routes={result?.routes ?? []} />
          {Boolean(result?.routes.length) && (
            <div className="map-legend">
              {result?.routes.map((route, index) => (
                <span key={String(route.vehicle_id)}>
                  <i style={{ backgroundColor: colors[index % colors.length] }} /> Véhicule{" "}
                  {route.vehicle_id}
                </span>
              ))}
            </div>
          )}
        </section>

        {result && (
          <section className="routes-section">
            <div className="section-title">
              <div>
                <p className="eyebrow">PLANIFICATION</p>
                <h2>Détail des véhicules</h2>
              </div>
              <span>{result.routes.length} véhicules</span>
            </div>
            <div className="route-cards">
              {result.routes.map((route, index) => (
                <RouteCard
                  key={String(route.vehicle_id)}
                  route={route}
                  color={colors[index % colors.length]}
                />
              ))}
            </div>
          </section>
        )}
      </div>

      <section id="section-flotte-equipe" className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <AddVehicleCard onVehicleAdded={() => void loadVehicles()} />
        <AddDriverCard vehicles={vehicles} />
      </section>

      <section
        id="section-commandes"
        className={`panel orders-panel${activeSection === "orders" ? " section-focus" : ""}`}
      >
        <div className="panel-heading">
          <div>
            <p className="eyebrow">SUIVI OPÉRATIONNEL</p>
            <h2>Commandes</h2>
          </div>
          <span className="orders-count">
            {orders.length} commande{orders.length === 1 ? "" : "s"}
          </span>
        </div>
        <OrdersTable orders={orders} />
      </section>
    </div>
  )
}

function RouteCard({ route, color }: { route: VehicleRoute; color: string }) {
  return (
    <article className="route-card">
      <div className="route-card-head">
        <span className="vehicle-dot" style={{ backgroundColor: color }} />
        <div>
          <strong>Véhicule {route.vehicle_id}</strong>
          <span>
            {route.stops.length} arrêts · {money(route.load_kg)} kg
          </span>
        </div>
        <span className="margin-pill">{money(route.net_tnd)} TND net</span>
      </div>
      <div className="route-metrics">
        <span>
          <RouteIcon size={14} /> {money(route.distance_km)} km
        </span>
        <span>
          <Clock3 size={14} /> {money(route.est_hours)} h
        </span>
        <span>
          <Package size={14} /> {money(route.capacity_kg)} kg capacité
        </span>
      </div>
    </article>
  )
}

export function OrdersTable({
  orders,
  onStatusChange,
}: {
  orders: Order[]
  onStatusChange?: (id: string, status: OrderStatus) => void
}) {
  if (!orders.length) {
    return (
      <div className="empty-table">
        <Package size={22} />
        <strong>Aucune commande</strong>
        <span>Ajoutez une livraison ou importez un fichier CSV pour commencer.</span>
      </div>
    )
  }
  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            <th>Commande</th>
            <th>Client</th>
            <th>Zone</th>
            <th>Charge</th>
            <th>Statut</th>
          </tr>
        </thead>
        <tbody>
          {orders.map((order) => (
            <tr key={order.id}>
              <td className="order-id">{order.id}</td>
              <td>{order.client}</td>
              <td>{order.zone}</td>
              <td>{money(order.charge_kg)} kg</td>
              <td>
                <StatusControl order={order} onChange={onStatusChange} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function StatusControl({
  order,
  onChange,
}: {
  order: Order
  onChange?: (id: string, status: OrderStatus) => void
}) {
  const [open, setOpen] = useState(false)
  const statusClass =
    order.statut === "Livré"
      ? "status-done"
      : order.statut === "Échec"
      ? "status-failed"
      : order.statut === "En route"
      ? "status-transit"
      : "status-pending"
  return (
    <div className="status-cell">
      <span className={`status-badge ${statusClass}`}>
        <i />
        {order.statut}
      </span>
      {onChange && (
        <div className="quick-status">
          {open ? (
            <>
              <button
                aria-label="Marquer en route"
                title="En route"
                onClick={() => {
                  onChange(order.id, "En route")
                  setOpen(false)
                }}
              >
                <Truck size={14} />
              </button>
              <button
                aria-label="Marquer livré"
                title="Livré"
                onClick={() => {
                  onChange(order.id, "Livré")
                  setOpen(false)
                }}
              >
                <Check size={14} />
              </button>
              <button
                aria-label="Marquer en échec"
                title="Échec"
                onClick={() => {
                  onChange(order.id, "Échec")
                  setOpen(false)
                }}
              >
                <X size={14} />
              </button>
            </>
          ) : (
            <button
              aria-label={`Modifier le statut de ${order.id}`}
              onClick={() => setOpen(true)}
            >
              <span>Modifier</span>
            </button>
          )}
        </div>
      )}
    </div>
  )
}

export function DriverDashboard({
  routes,
  orders,
  vehicles = [],
  onStatusChange,
}: {
  routes: VehicleRoute[]
  orders: Order[]
  vehicles?: FleetVehicle[]
  onStatusChange: (id: string, status: OrderStatus) => void
}) {
  const vehicleOptions = useMemo(() => {
    const map = new Map<string, { id: string; label: string }>()
    for (const v of vehicles) {
      const id = String(v.id)
      map.set(id, {
        id,
        label: v.name ? `${v.name} (${id})` : `Véhicule ${id}`,
      })
    }
    for (const r of routes) {
      const id = String(r.vehicle_id)
      if (!map.has(id)) {
        map.set(id, { id, label: `Véhicule ${id}` })
      }
    }
    return Array.from(map.values())
  }, [vehicles, routes])

  const [selectedVehicleId, setSelectedVehicleId] = useState<string>("")

  useEffect(() => {
    if (!vehicleOptions.length) {
      setSelectedVehicleId("")
      return
    }
    if (!selectedVehicleId || !vehicleOptions.some((opt) => opt.id === selectedVehicleId)) {
      setSelectedVehicleId(vehicleOptions[0].id)
    }
  }, [vehicleOptions, selectedVehicleId])

  const currentRoute =
    routes.find((route) => String(route.vehicle_id) === selectedVehicleId) ??
    (routes.length === 1 ? routes[0] : undefined)
  const stops = currentRoute?.stops ?? []

  return (
    <div className="driver-content">
      <div className="driver-header panel">
        <div>
          <p className="eyebrow">ESPACE LIVREUR</p>
          <h2>Votre tournée du jour</h2>
          <p className="muted-copy">Les informations de votre itinéraire en un coup d’œil.</p>
        </div>
        <label className="vehicle-select-label">
          Mon véhicule
          <select
            aria-label="Sélectionner un véhicule"
            value={selectedVehicleId}
            onChange={(e) => setSelectedVehicleId(e.target.value)}
            disabled={!vehicleOptions.length}
          >
            <option value="" disabled>
              {vehicleOptions.length ? "Choisir un véhicule" : "Aucun véhicule disponible"}
            </option>
            {vehicleOptions.map((opt) => (
              <option key={opt.id} value={opt.id}>
                {opt.label}
              </option>
            ))}
          </select>
        </label>
      </div>
      {!currentRoute ? (
        <div className="panel driver-empty">
          <Truck size={28} />
          <strong>Aucune tournée assignée</strong>
          <span>
            {vehicleOptions.length
              ? "Aucune tournée optimisée n’est encore assignée à ce véhicule."
              : "Les véhicules et tournées apparaîtront ici dès qu’ils seront enregistrés et optimisés."}
          </span>
        </div>
      ) : (
        <>
          <div className="driver-summary">
            <div className="driver-summary-item">
              <RouteIcon size={18} />
              <span>
                <strong>{money(currentRoute.distance_km)} km</strong>
                <small>Distance</small>
              </span>
            </div>
            <div className="driver-summary-item">
              <MapPin size={18} />
              <span>
                <strong>{currentRoute.stops.length} arrêts</strong>
                <small>Livraisons</small>
              </span>
            </div>
            <div className="driver-summary-item">
              <Clock3 size={18} />
              <span>
                <strong>{money(currentRoute.est_hours)} h</strong>
                <small>Durée estimée</small>
              </span>
            </div>
          </div>
          <section className="panel driver-map-panel">
            <div className="panel-heading">
              <div>
                <p className="eyebrow">NAVIGATION</p>
                <h2>Mon itinéraire</h2>
              </div>
              <span className="live-chip">
                <span /> Véhicule {currentRoute.vehicle_id}
              </span>
            </div>
            <RouteMap routes={[currentRoute]} />
          </section>
          <section className="stops-section">
            <div className="section-title">
              <div>
                <p className="eyebrow">VOTRE PARCOURS</p>
                <h2>Étapes de livraison</h2>
              </div>
              <span>{stops.length} arrêts</span>
            </div>
            {stops.length === 0 ? (
              <div className="panel empty-table">Aucun arrêt pour cette tournée.</div>
            ) : (
              <div className="stop-list">
                {stops.map((stop, index) => {
                  const order = orders.find((item) => item.id === stop.id)
                  const status = order?.statut ?? "En attente"
                  return (
                    <article className="stop-card" key={stop.id}>
                      <div className="stop-number">{index + 1}</div>
                      <div className="stop-info">
                        <div className="stop-title">
                          <strong>{stop.client}</strong>
                          <span className="stop-id">{stop.id}</span>
                        </div>
                        <p>
                          <MapPin size={14} /> {order?.zone ?? `${stop.lat}, ${stop.lon}`}{" "}
                          <span>·</span> {money(stop.charge_kg)} kg
                        </p>
                        <span
                          className={`status-badge ${
                            status === "Livré"
                              ? "status-done"
                              : status === "Échec"
                              ? "status-failed"
                              : status === "En route"
                              ? "status-transit"
                              : "status-pending"
                          }`}
                        >
                          <i />
                          {status}
                        </span>
                      </div>
                      <div className="stop-actions">
                        <button
                          className="action-transit"
                          disabled={status === "En route"}
                          onClick={() => onStatusChange(stop.id, "En route")}
                        >
                          En route
                        </button>
                        <button
                          className="action-delivered"
                          disabled={status === "Livré"}
                          onClick={() => onStatusChange(stop.id, "Livré")}
                        >
                          Livré
                        </button>
                        <button
                          className="action-failed"
                          disabled={status === "Échec"}
                          onClick={() => onStatusChange(stop.id, "Échec")}
                        >
                          Échec
                        </button>
                      </div>
                    </article>
                  )
                })}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  )
}