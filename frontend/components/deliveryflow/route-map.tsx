"use client"

import { Fragment, useEffect } from "react"
import { CircleMarker, MapContainer, Polyline, Popup, TileLayer, useMap } from "react-leaflet"
import type { VehicleRoute } from "@/services/api-service"

const COLORS = ["#2563EB", "#10B981", "#F59E0B", "#8B5CF6", "#EF4444", "#0891B2"]

function FitRoutes({ routes }: { routes: VehicleRoute[] }) {
  const map = useMap()
  useEffect(() => {
    const points = routes.flatMap((route) => route.stops.map((stop) => [stop.lat, stop.lon] as [number, number]))
    if (points.length) map.fitBounds(points, { padding: [36, 36], maxZoom: 13 })
  }, [map, routes])
  return null
}

export function RouteMap({ routes }: { routes: VehicleRoute[] }) {
  const points = routes.flatMap((route) => route.stops.map((stop) => [stop.lat, stop.lon] as [number, number]))
  const center: [number, number] = points[0] ?? [0, 0]
  return (
    <div className="route-map" aria-label="Carte des itinéraires">
      {points.length > 0 ? <MapContainer center={center} zoom={6} scrollWheelZoom className="leaflet-map">
        <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>' url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
        {routes.map((route, routeIndex) => {
          const color = COLORS[routeIndex % COLORS.length]
          const positions = route.stops.map((stop) => [stop.lat, stop.lon] as [number, number])
          return (
            <Fragment key={String(route.vehicle_id)}>
              {positions.length > 1 && <Polyline positions={positions} pathOptions={{ color, weight: 4, opacity: 0.8 }} />}
              {route.stops.map((stop, stopIndex) => (
                <CircleMarker key={`${route.vehicle_id}-${stop.id}`} center={[stop.lat, stop.lon]} radius={10} pathOptions={{ color: "#fff", weight: 3, fillColor: color, fillOpacity: 1 }}>
                  <Popup><strong>{stopIndex + 1}. {stop.client}</strong><br />{stop.id}</Popup>
                </CircleMarker>
              ))}
            </Fragment>
          )
        })}
        <FitRoutes routes={routes} />
      </MapContainer> : <div className="map-empty">Optimisez une tournée pour afficher les itinéraires</div>}
    </div>
  )
}
