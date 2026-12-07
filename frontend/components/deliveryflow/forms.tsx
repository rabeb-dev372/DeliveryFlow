"use client"

import { useRef, useState } from "react"
import { FileUp, LoaderCircle, Plus, Upload } from "lucide-react"
import type { Order } from "@/services/api-service"

type FleetProps = { onOptimize: (config: { num_vehicles: number; capacity_kg: number; cost_per_km: number }) => Promise<void>; onUpload: (orders: Order[]) => Promise<void>; busy: boolean }

export function FleetConfigForm({ onOptimize, onUpload, busy }: FleetProps) {
  const [numVehicles, setNumVehicles] = useState("")
  const [capacity, setCapacity] = useState("")
  const [cost, setCost] = useState("")
  const [fileError, setFileError] = useState("")
  const fileRef = useRef<HTMLInputElement>(null)
  async function upload(file?: File) {
    if (!file) return
    setFileError("")
    try {
      const rows = parseCsv(await file.text())
      const orders = rows.map((row) => ({
        id: required(row, "id"), client: required(row, "client"), zone: required(row, "zone"),
        lat: Number(required(row, "lat")), lon: Number(required(row, "lon")),
        charge_kg: Number(required(row, "charge_kg")), revenu_tnd: Number(required(row, "revenu_tnd")),
        statut: (row.statut || "En attente") as Order["statut"],
      }))
      if (orders.some((order) => !Number.isFinite(order.lat) || !Number.isFinite(order.lon) || !Number.isFinite(order.charge_kg) || !Number.isFinite(order.revenu_tnd))) throw new Error("Vérifiez les champs numériques du fichier.")
      await onUpload(orders)
    } catch (error) { setFileError(error instanceof Error ? error.message : "Impossible de lire ce fichier.") }
    if (fileRef.current) fileRef.current.value = ""
  }
  return (
    <section className="panel config-panel">
      <div className="panel-heading"><div><p className="eyebrow">PARAMÈTRES</p><h2>Configuration flotte</h2></div><span className="icon-tile"><Upload size={17} /></span></div>
      <form className="fleet-form" onSubmit={(event) => { event.preventDefault(); void onOptimize({ num_vehicles: Number(numVehicles), capacity_kg: Number(capacity), cost_per_km: Number(cost) }) }}>
        <label>Nombre de véhicules<input required min="1" type="number" value={numVehicles} onChange={(e) => setNumVehicles(e.target.value)} placeholder="Ex. 8" /></label>
        <label>Capacité par véhicule (kg)<input required min="0.1" step="any" type="number" value={capacity} onChange={(e) => setCapacity(e.target.value)} placeholder="Ex. 500" /></label>
        <label>Coût par kilomètre (TND)<input required min="0" step="any" type="number" value={cost} onChange={(e) => setCost(e.target.value)} placeholder="Ex. 0,85" /></label>
        <button className="button-primary optimize-button" type="submit" disabled={busy}>{busy ? <LoaderCircle className="spin" size={16} /> : null} Optimiser les tournées</button>
      </form>
      <div className="upload-divider"><span>ou importer les commandes</span></div>
      <button className="upload-button" type="button" onClick={() => fileRef.current?.click()} disabled={busy}><FileUp size={17} /> Importer un fichier CSV</button>
      <input ref={fileRef} className="visually-hidden" type="file" accept=".csv,text/csv" onChange={(e) => void upload(e.target.files?.[0])} aria-label="Importer un fichier CSV de commandes" />
      <p className="helper-text">Colonnes attendues : id, client, zone, lat, lon, charge_kg, revenu_tnd, statut</p>
      {fileError && <p className="form-error" role="alert">{fileError}</p>}
    </section>
  )
}

export function OrderEntryForm({ onAdd, busy }: { onAdd: (order: Order) => Promise<void>; busy: boolean }) {
  const [values, setValues] = useState({ id: "", client: "", zone: "", lat: "", lon: "", charge_kg: "", revenu_tnd: "", statut: "" as Order["statut"] | "" })
  function field(key: keyof typeof values, label: string, type = "text", placeholder = "") {
    return <label>{label}<input required type={type} step={type === "number" ? "any" : undefined} value={values[key]} placeholder={placeholder} onChange={(e) => setValues({ ...values, [key]: e.target.value })} /></label>
  }
  return (
    <section className="panel">
      <div className="panel-heading"><div><p className="eyebrow">NOUVELLE COMMANDE</p><h2>Ajouter une livraison</h2></div><span className="icon-tile"><Plus size={17} /></span></div>
      <form className="order-form" onSubmit={(event) => { event.preventDefault(); if (!values.statut) return; void onAdd({ id: values.id, client: values.client, zone: values.zone, lat: Number(values.lat), lon: Number(values.lon), charge_kg: Number(values.charge_kg), revenu_tnd: Number(values.revenu_tnd), statut: values.statut }).then(() => setValues({ id: "", client: "", zone: "", lat: "", lon: "", charge_kg: "", revenu_tnd: "", statut: "" })) }}>
        {field("id", "Référence", "text", "CMD-001")}{field("client", "Client", "text", "Nom du client")}{field("zone", "Zone", "text", "Tunis")}
        {field("lat", "Latitude", "number", "36.8")}{field("lon", "Longitude", "number", "10.1")}{field("charge_kg", "Charge (kg)", "number", "0")}{field("revenu_tnd", "Revenu (TND)", "number", "0")}
        <label>Statut<select required value={values.statut} onChange={(e) => setValues({ ...values, statut: e.target.value as Order["statut"] })}><option value="" disabled>Choisir un statut</option><option value="En attente">En attente</option><option value="En route">En route</option><option value="Livré">Livré</option><option value="Échec">Échec</option></select></label>
        <button className="button-primary add-order-button" type="submit" disabled={busy}>{busy ? <LoaderCircle className="spin" size={16} /> : <Plus size={16} />} Ajouter la commande</button>
      </form>
    </section>
  )
}

function required(row: Record<string, string>, key: string) {
  const value = row[key]?.trim()
  if (!value) throw new Error(`Colonne « ${key} » manquante ou vide.`)
  return value
}

function parseCsv(text: string): Record<string, string>[] {
  const lines = text.replace(/^\uFEFF/, "").split(/\r?\n/).filter((line) => line.trim())
  if (lines.length < 2) throw new Error("Le fichier doit contenir un en-tête et au moins une commande.")
  const delimiter = lines[0].includes(";") && !lines[0].includes(",") ? ";" : ","
  const split = (line: string) => {
    const cells: string[] = []; let cell = ""; let quoted = false
    for (let i = 0; i < line.length; i++) {
      if (line[i] === '"' && line[i + 1] === '"' && quoted) { cell += '"'; i++ }
      else if (line[i] === '"') quoted = !quoted
      else if (line[i] === delimiter && !quoted) { cells.push(cell.trim()); cell = "" }
      else cell += line[i]
    }
    cells.push(cell.trim()); return cells
  }
  const headers = split(lines[0]).map((header) => header.toLowerCase())
  return lines.slice(1).map((line) => Object.fromEntries(split(line).map((value, index) => [headers[index], value])))
}
