"use client"

import { useCallback, useEffect, useState } from "react"
import {
  Activity,
  AlertCircle,
  Bell,
  Boxes,
  CheckCircle2,
  CircleHelp,
  LayoutDashboard,
  LogOut,
  MapPinned,
  PackagePlus,
  Truck,
} from "lucide-react"
import { DriverDashboard, ManagerDashboard } from "@/components/deliveryflow/dashboards"
import { FleetConfigForm, OrderEntryForm } from "@/components/deliveryflow/forms"
import { LoginScreen } from "@/components/deliveryflow/login-screen"
import type {
  AuthUser,
  DepotCoords,
  FleetVehicle,
  Order,
  OrderStatus,
  OptimizationResult,
  VehicleRoute,
} from "@/services/api-service"
import { apiService, setActiveCompanyId } from "@/services/api-service"

const SESSION_STORAGE_KEY = "deliveryflow_session_user"

type ManagerSection = "overview" | "routes" | "orders"

const SECTION_META: Record<
  ManagerSection,
  { label: string; title: string; subtitle: string; targetId?: string }
> = {
  overview: {
    label: "Vue d’ensemble",
    title: "Vue d’ensemble",
    subtitle: "Pilotez votre flotte, importez vos commandes et optimisez les tournées.",
  },
  routes: {
    label: "Tournées",
    title: "Tournées & itinéraires",
    subtitle: "Visualisez la carte des tournées et le détail par véhicule.",
    targetId: "section-tournees",
  },
  orders: {
    label: "Commandes",
    title: "Suivi des commandes",
    subtitle: "Consultez les livraisons, importez un CSV ou ajoutez une nouvelle commande.",
    targetId: "section-commandes",
  },
}

export default function Page() {
  const [user, setUser] = useState<AuthUser | null>(null)
  const [authReady, setAuthReady] = useState(false)
  const [activeSection, setActiveSection] = useState<ManagerSection>("overview")
  const [orders, setOrders] = useState<Order[]>([])
  const [vehicles, setVehicles] = useState<FleetVehicle[]>([])
  const [savedRoutes, setSavedRoutes] = useState<VehicleRoute[]>([])
  const [depot, setDepot] = useState<DepotCoords>({ depot_lat: null, depot_lon: null })
  const [result, setResult] = useState<OptimizationResult | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [notice, setNotice] = useState("")

  useEffect(() => {
    try {
      const saved = window.localStorage.getItem(SESSION_STORAGE_KEY)
      if (saved) {
        const parsed = JSON.parse(saved) as AuthUser
        setActiveCompanyId(parsed.company_id ?? null)
        setUser(parsed)
      }
    } catch {
      // ignorer si localStorage est indisponible
    } finally {
      setAuthReady(true)
    }
  }, [])

  const refreshWorkspaceData = useCallback(async () => {
    setLoading(true)
    try {
      const companyId = user?.company_id ?? null
      const [fetchedOrders, fetchedVehicles, fetchedRoutes] = await Promise.all([
        apiService.getOrders(companyId),
        apiService.getVehicles(companyId).catch(() => [] as FleetVehicle[]),
        apiService.getRoutes(companyId).catch(() => [] as VehicleRoute[]),
      ])
      setOrders(fetchedOrders)
      setVehicles(fetchedVehicles)
      setSavedRoutes(fetchedRoutes)
      setError("")
    } catch {
      setError(
        "Impossible de joindre le serveur de livraison (127.0.0.1:8000). Vérifiez que l’API est démarrée."
      )
    } finally {
      setLoading(false)
    }
  }, [user?.company_id])

  useEffect(() => {
    if (!user) return
    setActiveCompanyId(user.company_id ?? null)
    setResult(null)
    void refreshWorkspaceData()
  }, [user, refreshWorkspaceData])

  function handleLoginSuccess(loggedUser: AuthUser) {
    setActiveCompanyId(loggedUser.company_id ?? null)
    setUser(loggedUser)
    setActiveSection("overview")
    setDepot({ depot_lat: null, depot_lon: null })
    setResult(null)
    setSavedRoutes([])
    setOrders([])
    setVehicles([])
    setError("")
    setNotice(`Connecté en tant que ${loggedUser.full_name}.`)
    try {
      window.localStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(loggedUser))
    } catch {
      // ignorer
    }
  }

  function handleLogout() {
    setActiveCompanyId(null)
    setUser(null)
    setActiveSection("overview")
    setDepot({ depot_lat: null, depot_lon: null })
    setResult(null)
    setSavedRoutes([])
    setOrders([])
    setVehicles([])
    setNotice("")
    setError("")
    try {
      window.localStorage.removeItem(SESSION_STORAGE_KEY)
    } catch {
      // ignorer
    }
  }

  function handleSelectSection(section: ManagerSection) {
    setActiveSection(section)
    const targetId = SECTION_META[section].targetId
    if (!targetId) {
      window.scrollTo({ top: 0, behavior: "smooth" })
      return
    }
    window.requestAnimationFrame(() => {
      document.getElementById(targetId)?.scrollIntoView({ behavior: "smooth", block: "start" })
    })
  }

  async function addOrder(order: Order) {
    setBusy(true)
    setError("")
    setNotice("")
    try {
      await apiService.saveOrders([...orders, order], user?.company_id)
      setOrders(await apiService.getOrders(user?.company_id))
      setNotice("Commande ajoutée avec succès.")
    } catch (e) {
      setError(e instanceof Error ? e.message : "Impossible d’ajouter la commande.")
    } finally {
      setBusy(false)
    }
  }

  async function importOrders(imported: Order[]) {
    setBusy(true)
    setError("")
    setNotice("")
    try {
      await apiService.saveOrders(imported, user?.company_id)
      setOrders(await apiService.getOrders(user?.company_id))
      setResult(null)
      setSavedRoutes([])
      setNotice(`${imported.length} commandes importées.`)
    } catch (e) {
      setError(e instanceof Error ? e.message : "L’import des commandes a échoué.")
    } finally {
      setBusy(false)
    }
  }

  async function optimize(config: { time_limit_s: number }) {
    setBusy(true)
    setError("")
    setNotice("")
    try {
      const optResult = await apiService.optimize(
        {
          orders,
          depot_lat: depot.depot_lat,
          depot_lon: depot.depot_lon,
          time_limit_s: config.time_limit_s,
        },
        user?.company_id
      )
      setResult(optResult)
      setSavedRoutes(optResult.routes ?? [])
      const warnText = optResult.warnings?.length ? ` (${optResult.warnings.join(" ")})` : ""
      setNotice(`Optimisation des tournées terminée.${warnText}`)
    } catch (e) {
      setError(e instanceof Error ? e.message : "L’optimisation a échoué.")
    } finally {
      setBusy(false)
    }
  }

  async function changeStatus(id: string, statut: OrderStatus) {
    setError("")
    try {
      await apiService.updateStatus(id, statut, user?.company_id)
      setOrders((current) =>
        current.map((order) => (order.id === id ? { ...order, statut } : order))
      )
      setNotice(`Statut de ${id} mis à jour.`)
    } catch (e) {
      setError(e instanceof Error ? e.message : "La mise à jour du statut a échoué.")
    }
  }

  if (!authReady) {
    return null
  }

  if (!user) {
    return <LoginScreen onSuccess={handleLoginSuccess} />
  }

  const isSociete = user.role === "societe"
  const currentMeta = SECTION_META[activeSection]
  const activeRoutes = result?.routes ?? savedRoutes
  const driverRoutes = isSociete
    ? activeRoutes
    : user.vehicle_id
      ? activeRoutes.filter((route) => String(route.vehicle_id) === String(user.vehicle_id))
      : activeRoutes

  return (
    <main className="app-shell">
      <aside className="sidebar">
        <a className="brand" href="#accueil">
          <span className="brand-mark">
            <Boxes size={20} strokeWidth={2.4} />
          </span>
          <span>
            delivery<span>flow</span>
          </span>
        </a>
        <div className="workspace-label">
          {isSociete ? "ESPACE SOCIÉTÉ" : "ESPACE LIVREUR"}
        </div>
        <nav className="side-nav" aria-label="Navigation principale">
          {isSociete ? (
            <>
              <button
                className={activeSection === "overview" ? "selected" : ""}
                type="button"
                onClick={() => handleSelectSection("overview")}
              >
                <LayoutDashboard size={18} /> Tableau de bord
              </button>
              <button
                className={activeSection === "routes" ? "selected" : ""}
                type="button"
                onClick={() => handleSelectSection("routes")}
              >
                <MapPinned size={18} /> Tournées
              </button>
              <button
                className={activeSection === "orders" ? "selected" : ""}
                type="button"
                onClick={() => handleSelectSection("orders")}
              >
                <PackagePlus size={18} /> Commandes
              </button>
            </>
          ) : (
            <button className="selected" type="button">
              <Truck size={18} /> Ma tournée
            </button>
          )}
        </nav>
        <div className="sidebar-bottom">
          <div className="api-status">
            <span className={error.includes("Impossible de joindre") ? "api-dot offline" : "api-dot"} />
            <span>API logistique</span>
            <small>
              {error.includes("Impossible de joindre") ? "Hors ligne" : loading ? "Connexion…" : "Connectée"}
            </small>
          </div>
          <button className="help-link" type="button">
            <CircleHelp size={17} /> Centre d’aide
          </button>
          <div className="profile">
            <span className="profile-avatar">
              {user.full_name
                .split(" ")
                .map((part) => part[0])
                .join("")
                .slice(0, 2)
                .toUpperCase()}
            </span>
            <span>
              <strong>{user.full_name}</strong>
              <small>{isSociete ? "Société" : `Livreur · Véh. ${user.vehicle_id ?? "—"}`}</small>
            </span>
            <Activity size={16} />
          </div>
        </div>
      </aside>

      <section className="main-area">
        <header className="topbar">
          <div className="breadcrumb">
            <span>{isSociete ? "Espace Société" : "Espace Livreur"}</span>
            <span className="breadcrumb-divider">/</span>
            <strong>{isSociete ? currentMeta.label : "Itinéraire et livraisons"}</strong>
          </div>
          <div className="top-actions">
            <span className="date-label">{user.full_name}</span>
            <button className="icon-button" aria-label="Notifications" type="button">
              <Bell size={18} />
              <i />
            </button>
            <button
              type="button"
              onClick={handleLogout}
              className="icon-button"
              title="Déconnexion"
              aria-label="Déconnexion"
            >
              <LogOut size={17} />
            </button>
            <span className="top-avatar">{isSociete ? "SC" : "LV"}</span>
          </div>
        </header>

        <div className="page-wrap">
          <div className="page-heading">
            <div>
              <div className="heading-kicker">
                <span className="kicker-dot" />{" "}
                {isSociete ? "ESPACE SOCIÉTÉ · PILOTAGE FLOTTE" : "ESPACE LIVREUR · EXÉCUTION TOURNÉE"}
              </div>
              <h1>{isSociete ? currentMeta.title : "Espace livreur"}</h1>
              <p>
                {isSociete
                  ? currentMeta.subtitle
                  : "Consultez votre itinéraire assigné et mettez à jour le statut de chaque livraison."}
              </p>
            </div>
          </div>

          {error && (
            <div className="message message-error" role="alert">
              <AlertCircle size={17} />
              <span>{error}</span>
              <button type="button" onClick={() => void refreshWorkspaceData()}>
                Réessayer
              </button>
            </div>
          )}

          {notice && (
            <div className="message message-success" role="status">
              <CheckCircle2 size={17} />
              <span>{notice}</span>
              <button type="button" aria-label="Fermer" onClick={() => setNotice("")}>
                ×
              </button>
            </div>
          )}

          {isSociete ? (
            <div className="manager-layout">
              <div className="manager-primary">
                <ManagerDashboard
                  result={result}
                  orders={orders}
                  currentUser={user}
                  depot={depot}
                  onDepotChange={setDepot}
                  activeSection={activeSection}
                />
              </div>
              <aside className="manager-aside">
                <FleetConfigForm onOptimize={optimize} onUpload={importOrders} busy={busy} />
                <OrderEntryForm onAdd={addOrder} busy={busy} />
              </aside>
            </div>
          ) : (
            <DriverDashboard
              routes={driverRoutes}
              orders={orders}
              vehicles={vehicles}
              onStatusChange={changeStatus}
            />
          )}
        </div>

        <footer className="footer">
          <span>DeliveryFlow · Gestion intelligente des livraisons</span>
          <span>Propulsé par votre API logistique</span>
        </footer>
      </section>
    </main>
  )
}