export type OrderStatus = "En attente" | "En route" | "Livré" | "Échec"

export type UserRole = "societe" | "livreur"

export type AuthUser = {
  id: number
  company_id: number
  username: string
  role: UserRole
  vehicle_id: string | null
  full_name: string
  join_code?: string
  token: string
}

export type RegisterPayload = {
  username: string
  password: string
  full_name?: string
  role?: UserRole
  company_name?: string
  join_code?: string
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
  kind?: "standard" | "frigorifique"
  capacity_kg: number
  cost_per_km: number
  driver_day_cost?: number
  max_hours?: number
}

export type DepotCoords = {
  depot_lat: number | null
  depot_lon: number | null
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

let activeCompanyId: number | null = null

export function setActiveCompanyId(companyId: number | null): void {
  activeCompanyId = companyId && companyId > 0 ? companyId : null
}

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

async function request<T>(
  path: string,
  init?: RequestInit & { companyId?: number | null }
): Promise<T> {
  const { companyId, headers: customHeaders, ...rest } = init ?? {}
  const resolvedCompanyId = companyId !== undefined ? companyId : activeCompanyId
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(resolvedCompanyId ? { "X-Company-Id": String(resolvedCompanyId) } : {}),
    ...(customHeaders as Record<string, string> | undefined),
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...rest,
    headers,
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

function normalizeAuthUser(
  data: Partial<AuthUser> & { user?: Partial<AuthUser>; join_code?: string }
): AuthUser {
  const u = data.user ?? data
  const cid = Number(u.company_id ?? data.company_id ?? 0)
  return {
    id: Number(u.id ?? 0),
    company_id: cid,
    username: String(u.username ?? ""),
    role: (u.role ?? "societe") as UserRole,
    vehicle_id: u.vehicle_id ?? null,
    full_name: String(u.full_name ?? u.username ?? ""),
    join_code: u.join_code ?? data.join_code,
    token: String(u.token ?? ""),
  }
}

export const apiService = {
  login: async (username: string, password: string): Promise<AuthUser> => {
    const data = await request<Partial<AuthUser> & { user?: Partial<AuthUser> }>("/api/login", {
      method: "POST",
      body: JSON.stringify({ username: username.trim().toLowerCase(), password }),
    })
    const user = normalizeAuthUser(data)
    setActiveCompanyId(user.company_id)
    return user
  },
  register: async (payload: RegisterPayload): Promise<AuthUser> => {
    const data = await request<Partial<AuthUser> & { user?: Partial<AuthUser> }>("/api/register", {
      method: "POST",
      body: JSON.stringify({
        username: payload.username.trim().toLowerCase(),
        password: payload.password,
        full_name: (payload.full_name ?? "").trim(),
        role: payload.role ?? "societe",
        company_name: (payload.company_name ?? "").trim(),
        join_code: (payload.join_code ?? "").trim().toUpperCase(),
        vehicle_id: payload.vehicle_id ? payload.vehicle_id.trim() : null,
      }),
    })
    const user = normalizeAuthUser(data)
    setActiveCompanyId(user.company_id)
    return user
  },
  createUser: (
    payload: {
      username: string
      password: string
      role: UserRole
      full_name: string
      join_code?: string
      company_name?: string
      vehicle_id?: string | null
    },
    companyId?: number | null
  ) =>
    request<{
      status?: string
      username?: string
      role?: UserRole
      id?: number
      company_id?: number
      vehicle_id?: string | null
    }>(
      "/api/users",
      {
        method: "POST",
        companyId,
        body: JSON.stringify(payload),
      }
    ),
  getDepot: (username: string, companyId?: number | null) =>
    request<DepotCoords>(`/api/depot?username=${encodeURIComponent(username.trim().toLowerCase())}`, {
      companyId,
    }),
  saveDepot: (username: string, depotLat: number, depotLon: number, companyId?: number | null) =>
    request<{ status: string; username: string; depot_lat: number; depot_lon: number }>(
      "/api/depot",
      {
        method: "PUT",
        companyId,
        body: JSON.stringify({
          username: username.trim().toLowerCase(),
          depot_lat: depotLat,
          depot_lon: depotLon,
          company_id: companyId ?? activeCompanyId,
        }),
      }
    ),
  getVehicles: (companyId?: number | null) =>
    request<FleetVehicle[]>("/api/vehicles", { companyId }),
  addVehicle: (vehicle: FleetVehicle, companyId?: number | null) =>
    request<{ id: string }>("/api/vehicles", {
      method: "POST",
      companyId,
      body: JSON.stringify(vehicle),
    }),
  getOrders: (companyId?: number | null) =>
    request<Order[]>("/api/orders", { companyId }),
  getRoutes: (companyId?: number | null) =>
    request<VehicleRoute[]>("/api/routes", { companyId }),
  saveOrders: (orders: Order[], companyId?: number | null) =>
    request<unknown>("/api/orders", {
      method: "POST",
      companyId,
      body: JSON.stringify(orders),
    }),
  optimize: (
    payload: {
      orders: Order[]
      depot_lat?: number | null
      depot_lon?: number | null
      time_limit_s?: number
    },
    companyId?: number | null
  ) =>
    request<OptimizationResult>("/api/optimize", {
      method: "POST",
      companyId,
      body: JSON.stringify({
        ...payload,
        company_id: companyId ?? activeCompanyId,
      }),
    }),
  updateStatus: (id: string, statut: OrderStatus, companyId?: number | null) =>
    request<unknown>(`/api/orders/${encodeURIComponent(id)}/status`, {
      method: "PATCH",
      companyId,
      body: JSON.stringify({ statut }),
    }),
  changePassword: (userId: number, oldPassword: string, newPassword: string) =>
    request<{ status: string; message?: string }>("/api/change-password", {
      method: "POST",
      body: JSON.stringify({
        user_id: userId,
        old_password: oldPassword,
        new_password: newPassword,
      }),
    }),
}