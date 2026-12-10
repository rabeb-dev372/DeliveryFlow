"use client"

import { useEffect, useState, type FormEvent } from "react"
import { UserPlus } from "lucide-react"
import { apiService, type FleetVehicle } from "@/services/api-service"

interface AddDriverCardProps {
  vehicles: FleetVehicle[]
  onDriverCreated?: () => void
}

export function AddDriverCard({ vehicles, onDriverCreated }: AddDriverCardProps) {
  const [fullName, setFullName] = useState("")
  const [username, setUsername] = useState("")
  const [password, setPassword] = useState("")
  const [vehicleId, setVehicleId] = useState("")
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)

  useEffect(() => {
    if (vehicles.length > 0 && !vehicles.some((v) => String(v.id) === vehicleId)) {
      setVehicleId(String(vehicles[0].id))
    }
  }, [vehicles, vehicleId])

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    setError(null)
    setSuccess(null)

    if (!vehicleId) {
      setError("Ajoutez d'abord un véhicule avant de créer un compte livreur.")
      return
    }

    setLoading(true)
    try {
      await apiService.createUser({
        username: username.trim(),
        password,
        role: "livreur",
        full_name: fullName.trim(),
        vehicle_id: vehicleId,
      })
      setSuccess(`Compte livreur « ${username.trim()} » créé (${vehicleId}).`)
      setFullName("")
      setUsername("")
      setPassword("")
      onDriverCreated?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erreur lors de la création du livreur.")
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="rounded-2xl border border-[#e6dff0] bg-white p-5 shadow-[0_8px_24px_rgba(126,34,206,0.05)]">
      <div className="mb-4 flex items-center gap-2.5">
        <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#f3e8ff] text-[#7e22ce]">
          <UserPlus size={18} />
        </div>
        <div>
          <p className="text-[11px] font-semibold tracking-wider text-[#7e22ce] uppercase">
            Équipe
          </p>
          <h3 className="text-base font-bold text-[#1e1926]">Ajouter un livreur</h3>
        </div>
      </div>

      {vehicles.length === 0 && (
        <div className="mb-3 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs font-medium text-amber-800">
          Aucun véhicule dans la flotte : ajoutez d&apos;abord un véhicule ci-dessus.
        </div>
      )}

      <form onSubmit={handleSubmit} className="space-y-3">
        <div>
          <label className="mb-1 block text-xs font-semibold text-[#5b5368]">
            Nom complet
          </label>
          <input
            type="text"
            required
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            placeholder="ex. Karim Ben Ali"
            className="w-full rounded-xl border border-[#e6dff0] bg-[#faf8fc] px-3 py-2 text-sm text-[#1e1926] outline-none transition focus:border-[#7e22ce] focus:bg-white focus:ring-4 focus:ring-[#f3e8ff]"
          />
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label className="mb-1 block text-xs font-semibold text-[#5b5368]">
              Identifiant / email
            </label>
            <input
              type="text"
              required
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="ex. karim@dropex.tn"
              className="w-full rounded-xl border border-[#e6dff0] bg-[#faf8fc] px-3 py-2 text-sm text-[#1e1926] outline-none transition focus:border-[#7e22ce] focus:bg-white focus:ring-4 focus:ring-[#f3e8ff]"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-[#5b5368]">
              Mot de passe
            </label>
            <input
              type="password"
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Min. 8 caractères"
              className="w-full rounded-xl border border-[#e6dff0] bg-[#faf8fc] px-3 py-2 text-sm text-[#1e1926] outline-none transition focus:border-[#7e22ce] focus:bg-white focus:ring-4 focus:ring-[#f3e8ff]"
            />
          </div>
        </div>

        <div>
          <label className="mb-1 block text-xs font-semibold text-[#5b5368]">
            Véhicule rattaché
          </label>
          <select
            required
            value={vehicleId}
            disabled={vehicles.length === 0}
            onChange={(e) => setVehicleId(e.target.value)}
            className="w-full rounded-xl border border-[#e6dff0] bg-[#faf8fc] px-3 py-2 text-sm text-[#1e1926] outline-none transition focus:border-[#7e22ce] focus:bg-white focus:ring-4 focus:ring-[#f3e8ff] disabled:opacity-60"
          >
            {vehicles.length === 0 ? (
              <option value="">Aucun véhicule disponible</option>
            ) : (
              vehicles.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.name && v.name !== v.id ? `${v.name} (${v.id})` : v.id} — {v.capacity_kg} kg
                </option>
              ))
            )}
          </select>
        </div>

        {error && (
          <div className="rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs font-medium text-red-700">
            {error}
          </div>
        )}
        {success && (
          <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs font-medium text-emerald-700">
            {success}
          </div>
        )}

        <button
          type="submit"
          disabled={loading || vehicles.length === 0}
          className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#7e22ce] px-4 py-2.5 text-sm font-semibold text-white shadow-[0_4px_12px_rgba(126,34,206,0.22)] transition hover:bg-[#6b21a8] disabled:opacity-60"
        >
          <UserPlus size={16} />
          {loading ? "Création..." : "Créer le compte livreur"}
        </button>
      </form>
    </div>
  )
}