export type OrderStatus = "En attente" | "En route" | "Livré" | "Échec"

export type UserRole = "societe" | "livreur"

export type AuthUser = {
  id: number
  username: string
  role: UserRole
  vehicle_id: string | null
  full_name: string
  token: string
}

export type RegisterPayload = {
  username: string
  password: string
  full_name?: string
  role?: UserRole
  vehicle_id?: string | null
}

export type Order = {
  id: string
  client: string
  zone: string
  lat: number
  lon: number
  charge_kg: number
  revenu_tnd: number
  statut: OrderStatus
}

export type FleetVehicle = {
  id: string
  name: string
  capacity_kg: number
  cost_per_km: number
  driver_day_cost?: number
  max_hours?: number
}

export type RouteStop = Pick<Order, "id" | "client" | "lat" | "lon" | "charge_kg">

export type VehicleRoute = {
  vehicle_id: string | number
  distance_km: number
  load_kg: number
  capacity_kg: number
  est_hours: number
  revenue_tnd: number
  cost_tnd: number
  net_tnd: number
  stops: RouteStop[]
}

export type OptimizationResult = {
  status: "OK"
  summary: {
    vehicles_used: number
    total_distance_km: number
    total_revenue_tnd: number
    total_net_tnd: number
  }
  routes: VehicleRoute[]
  dropped?: string[]
  warnings?: string[]
}

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000"

function formatErrorDetail(detail: unknown, fallback: string): string {
  if (typeof detail === "string" && detail.trim()) {
    return detail
  }
  if (Array.isArray(detail)) {
    const parts = detail
      .map((item) => {
        if (typeof item === "string") return item
        if (item && typeof item === "object") {
          const obj = item as { msg?: unknown; loc?: unknown }
          const loc = Array.isArray(obj.loc)
            ? obj.loc.filter((part) => part !== "body").join(".")
            : ""
          const msg = typeof obj.msg === "string" ? obj.msg : JSON.stringify(item)
          return loc ? `${loc} : ${msg}` : msg
        }
        return String(item)
      })
      .filter(Boolean)
    if (parts.length > 0) return parts.join(" · ")
  }
  if (detail && typeof detail === "object") {
    return JSON.stringify(detail)
  }
  return fallback
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  })
  if (!response.ok) {
    let message = `Erreur API (${response.status})`
    const raw = await response.text()
    if (raw) {
      try {
        const parsed = JSON.parse(raw)
        message = formatErrorDetail(parsed?.detail, raw)
      } catch {
        message = raw
      }
    }
    throw new Error(message)
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

function normalizeAuthUser(data: Partial<AuthUser> & { user?: Partial<AuthUser> }): AuthUser {
  const u = data.user ?? data
  return {
    id: Number(u.id ?? 0),
    username: String(u.username ?? ""),
    role: (u.role ?? "societe") as UserRole,
    vehicle_id: u.vehicle_id ?? null,
    full_name: String(u.full_name ?? u.username ?? ""),
    token: String(u.token ?? ""),
  }
}

export const apiService = {
  login: async (username: string, password: string): Promise<AuthUser> => {
    const data = await request<Partial<AuthUser> & { user?: Partial<AuthUser> }>("/api/login", {
      method: "POST",
      body: JSON.stringify({ username: username.trim(), password }),
    })
    return normalizeAuthUser(data)
  },
  register: async (payload: RegisterPayload): Promise<AuthUser> => {
    const data = await request<Partial<AuthUser> & { user?: Partial<AuthUser> }>("/api/register", {
      method: "POST",
      body: JSON.stringify({
        username: payload.username.trim(),
        password: payload.password,
        full_name: (payload.full_name ?? "").trim(),
        role: payload.role ?? "societe",
        vehicle_id: payload.vehicle_id ? payload.vehicle_id.trim() : null,
      }),
    })
    return normalizeAuthUser(data)
  },
  createUser: (payload: {
    username: string
    password: string
    role: UserRole
    full_name: string
    vehicle_id?: string | null
  }) =>
    request<{ status: string; username: string; role: UserRole }>("/api/users", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getVehicles: () => request<FleetVehicle[]>("/api/vehicles"),
  addVehicle: (vehicle: FleetVehicle) =>
    request<{ id: string }>("/api/vehicles", {
      method: "POST",
      body: JSON.stringify(vehicle),
    }),
  getOrders: () => request<Order[]>("/api/orders"),
  saveOrders: (orders: Order[]) =>
    request<unknown>("/api/orders", { method: "POST", body: JSON.stringify(orders) }),
  optimize: (payload: {
    orders: Order[]
    depot_lat?: number | null
    depot_lon?: number | null
    time_limit_s?: number
  }) =>
    request<OptimizationResult>("/api/optimize", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateStatus: (id: string, statut: OrderStatus) =>
    request<unknown>(`/api/orders/${encodeURIComponent(id)}/status`, {
      method: "PATCH",
      body: JSON.stringify({ statut }),
    }),
  resetPassword: (username: string, newPassword: string) =>
    request<{ status: string; message?: string }>("/api/reset-password", {
      method: "POST",
      body: JSON.stringify({
        username: username.trim(),
        new_password: newPassword,
      }),
    }),
}