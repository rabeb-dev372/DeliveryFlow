"use client"

import { useState, type FormEvent } from "react"
import { PlusCircle, Truck } from "lucide-react"
import { apiService, type FleetVehicle } from "@/services/api-service"

interface AddVehicleCardProps {
  onVehicleAdded?: (vehicle: FleetVehicle) => void
}

export function AddVehicleCard({ onVehicleAdded }: AddVehicleCardProps) {
  const [id, setId] = useState("")
  const [name, setName] = useState("")
  const [capacityKg, setCapacityKg] = useState("500")
  const [costPerKm, setCostPerKm] = useState("0.85")
  const [driverDayCost, setDriverDayCost] = useState("45")
  const [maxHours, setMaxHours] = useState("8")
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    setError(null)
    setSuccess(null)
    setLoading(true)

    const vehicle: FleetVehicle = {
      id: id.trim(),
      name: name.trim() || id.trim(),
      capacity_kg: Number(capacityKg),
      cost_per_km: Number(costPerKm),
      driver_day_cost: Number(driverDayCost),
      max_hours: Number(maxHours),
    }

    try {
      await apiService.addVehicle(vehicle)
      setSuccess(`Véhicule « ${vehicle.id} » ajouté à la flotte.`)
      setId("")
      setName("")
      onVehicleAdded?.(vehicle)
    } catch (err) {
      setError(err instanceof Error ? err.message : "Impossible d'ajouter le véhicule.")
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="rounded-2xl border border-[#e6dff0] bg-white p-5 shadow-[0_8px_24px_rgba(126,34,206,0.05)]">
      <div className="mb-4 flex items-center gap-2.5">
        <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#f3e8ff] text-[#7e22ce]">
          <Truck size={18} />
        </div>
        <div>
          <p className="text-[11px] font-semibold tracking-wider text-[#7e22ce] uppercase">
            Flotte
          </p>
          <h3 className="text-base font-bold text-[#1e1926]">Ajouter un véhicule</h3>
        </div>
      </div>

      <form onSubmit={handleSubmit} className="space-y-3">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label className="mb-1 block text-xs font-semibold text-[#5b5368]">
              Matricule / ID
            </label>
            <input
              type="text"
              required
              value={id}
              onChange={(e) => setId(e.target.value)}
              placeholder="ex. 123 TUN 4567"
              className="w-full rounded-xl border border-[#e6dff0] bg-[#faf8fc] px-3 py-2 text-sm text-[#1e1926] outline-none transition focus:border-[#7e22ce] focus:bg-white focus:ring-4 focus:ring-[#f3e8ff]"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-[#5b5368]">
              Nom / modèle
            </label>
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="ex. Fourgonnette 1"
              className="w-full rounded-xl border border-[#e6dff0] bg-[#faf8fc] px-3 py-2 text-sm text-[#1e1926] outline-none transition focus:border-[#7e22ce] focus:bg-white focus:ring-4 focus:ring-[#f3e8ff]"
            />
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="mb-1 block text-xs font-semibold text-[#5b5368]">
              Capacité (kg)
            </label>
            <input
              type="number"
              min={1}
              step="any"
              required
              value={capacityKg}
              onChange={(e) => setCapacityKg(e.target.value)}
              className="w-full rounded-xl border border-[#e6dff0] bg-[#faf8fc] px-3 py-2 text-sm text-[#1e1926] outline-none transition focus:border-[#7e22ce] focus:bg-white focus:ring-4 focus:ring-[#f3e8ff]"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-[#5b5368]">
              Coût / km (TND)
            </label>
            <input
              type="number"
              min={0}
              step="any"
              required
              value={costPerKm}
              onChange={(e) => setCostPerKm(e.target.value)}
              className="w-full rounded-xl border border-[#e6dff0] bg-[#faf8fc] px-3 py-2 text-sm text-[#1e1926] outline-none transition focus:border-[#7e22ce] focus:bg-white focus:ring-4 focus:ring-[#f3e8ff]"
            />
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="mb-1 block text-xs font-semibold text-[#5b5368]">
              Coût jour livreur (TND)
            </label>
            <input
              type="number"
              min={0}
              step="any"
              value={driverDayCost}
              onChange={(e) => setDriverDayCost(e.target.value)}
              className="w-full rounded-xl border border-[#e6dff0] bg-[#faf8fc] px-3 py-2 text-sm text-[#1e1926] outline-none transition focus:border-[#7e22ce] focus:bg-white focus:ring-4 focus:ring-[#f3e8ff]"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-[#5b5368]">
              Heures max / j
            </label>
            <input
              type="number"
              min={1}
              max={24}
              step="any"
              value={maxHours}
              onChange={(e) => setMaxHours(e.target.value)}
              className="w-full rounded-xl border border-[#e6dff0] bg-[#faf8fc] px-3 py-2 text-sm text-[#1e1926] outline-none transition focus:border-[#7e22ce] focus:bg-white focus:ring-4 focus:ring-[#f3e8ff]"
            />
          </div>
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
          disabled={loading}
          className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#7e22ce] px-4 py-2.5 text-sm font-semibold text-white shadow-[0_4px_12px_rgba(126,34,206,0.22)] transition hover:bg-[#6b21a8] disabled:opacity-60"
        >
          <PlusCircle size={16} />
          {loading ? "Ajout en cours..." : "Ajouter le véhicule"}
        </button>
      </form>
    </div>
  )
}