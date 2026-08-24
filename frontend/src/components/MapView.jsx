import React, { useEffect } from "react";
import { MapContainer, TileLayer, CircleMarker, Popup, useMap } from "react-leaflet";
import { operatorColor, confidenceColor } from "@/lib/format";

function Recenter({ center }) {
  const map = useMap();
  useEffect(() => {
    if (center) map.setView(center, map.getZoom() || 13);
  }, [center]); // eslint-disable-line
  return null;
}

export function MapView({ cells = [], points = [], onSelect, center }) {
  const c = center || (points[0] ? [points[0].lat, points[0].lon] : [48.8566, 2.3522]);

  return (
    <MapContainer center={c} zoom={13} className="h-full w-full" zoomControl={true} data-testid="leaflet-map">
      <TileLayer
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        attribution='&copy; OpenStreetMap'
        className="dark-tiles"
      />
      <Recenter center={center} />

      {points.map((p) => (
        <CircleMarker key={p.id} center={[p.lat, p.lon]} radius={7}
          pathOptions={{ color: "#007AFF", fillColor: "#007AFF", fillOpacity: 0.9, weight: 2 }}>
          <Popup>
            <div className="mono text-xs">
              <b>{p.name}</b><br />{p.lat.toFixed(5)}, {p.lon.toFixed(5)}<br />{p.source}
            </div>
          </Popup>
        </CircleMarker>
      ))}

      {cells.filter((cl) => cl.est_lat && cl.est_lon).map((cl) => (
        <CircleMarker key={cl.cell_key} center={[cl.est_lat, cl.est_lon]}
          radius={5 + cl.confidence * 9}
          eventHandlers={{ click: () => onSelect && onSelect(cl.cell_key) }}
          pathOptions={{
            color: operatorColor(cl.operator),
            fillColor: operatorColor(cl.operator),
            fillOpacity: cl.status === "active" ? 0.55 : 0.15,
            weight: 1.5,
            dashArray: cl.status === "lost" ? "3 3" : null,
          }}>
          <Popup>
            <div className="mono text-xs">
              <b>{cl.operator}</b><br />
              CID {cl.cell_id} · LAC {cl.lac}<br />
              ARFCN {cl.arfcn} · {cl.avg_power} dBm<br />
              <span style={{ color: confidenceColor(cl.confidence) }}>
                Confiance {(cl.confidence * 100).toFixed(0)}%
              </span>
            </div>
          </Popup>
        </CircleMarker>
      ))}
    </MapContainer>
  );
}
