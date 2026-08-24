import React, { useEffect } from "react";
import { MapContainer, TileLayer, CircleMarker, Circle, Polyline, Marker, Popup, useMap } from "react-leaflet";
import L from "leaflet";
import "leaflet.heat";
import { operatorColor, confidenceColor, securityColor } from "@/lib/format";

const meIcon = L.divIcon({
  className: "",
  html: '<div class="gps-dot"></div>',
  iconSize: [20, 20],
  iconAnchor: [10, 10],
});

function flagIcon(color, crit) {
  return L.divIcon({
    className: "",
    html: `<div class="threat-flag ${crit ? "crit" : ""}" style="--fc:${color}"></div>`,
    iconSize: [16, 22],
    iconAnchor: [3, 22],
  });
}

function Recenter({ center }) {
  const map = useMap();
  useEffect(() => {
    if (center) map.setView(center, map.getZoom() || 13);
  }, [center]); // eslint-disable-line
  return null;
}

function Follow({ pos }) {
  const map = useMap();
  useEffect(() => {
    if (pos) map.panTo([pos.lat, pos.lon], { animate: true });
  }, [pos?.lat, pos?.lon]); // eslint-disable-line
  return null;
}

function HeatLayer({ points = [] }) {
  const map = useMap();
  useEffect(() => {
    if (!points.length) return undefined;
    const layer = L.heatLayer(points, {
      radius: 30, blur: 22, maxZoom: 17, minOpacity: 0.28,
      gradient: { 0.2: "#22d3ee", 0.4: "#84cc16", 0.6: "#f59e0b", 0.8: "#f97316", 1.0: "#ef4444" },
    });
    layer.addTo(map);
    return () => { map.removeLayer(layer); };
  }, [points, map]);
  return null;
}

// Keeps the Leaflet canvas in sync with its container across zoom / resize /
// browser-zoom / mobile viewport changes (fixes grey / missing tiles).
function MapAutoSize() {
  const map = useMap();
  useEffect(() => {
    const invalidate = () => map.invalidateSize({ animate: false });
    const t0 = setTimeout(invalidate, 150);
    const t1 = setTimeout(invalidate, 600);
    let raf = 0;
    const onResize = () => { cancelAnimationFrame(raf); raf = requestAnimationFrame(invalidate); };
    const container = map.getContainer();
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(onResize) : null;
    if (ro) ro.observe(container);
    window.addEventListener("resize", onResize);
    window.addEventListener("orientationchange", onResize);
    return () => {
      clearTimeout(t0); clearTimeout(t1); cancelAnimationFrame(raf);
      if (ro) ro.disconnect();
      window.removeEventListener("resize", onResize);
      window.removeEventListener("orientationchange", onResize);
    };
  }, [map]);
  return null;
}

export function MapView({ cells = [], points = [], onSelect, center, livePos, gpsTrack = [], follow, anfrSites = [], securityByKey = null, colorByKey = null, threatFlags = [], heatPoints = null }) {
  const c = center || (livePos ? [livePos.lat, livePos.lon] : (points[0] ? [points[0].lat, points[0].lon] : [48.8566, 2.3522]));

  return (
    <MapContainer center={c} zoom={13} minZoom={3} maxZoom={19} className="h-full w-full" zoomControl={true} data-testid="leaflet-map">
      <TileLayer
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        attribution='&copy; OpenStreetMap'
        className="dark-tiles"
        maxZoom={19}
        maxNativeZoom={19}
        keepBuffer={4}
      />
      <MapAutoSize />
      <Recenter center={center} />
      {follow && livePos && <Follow pos={livePos} />}
      {heatPoints && heatPoints.length > 0 && <HeatLayer points={heatPoints} />}

      {anfrSites.map((s, i) => (
        <CircleMarker key={`anfr-${i}`} center={[s.lat, s.lon]} radius={3}
          pathOptions={{ color: "#10B981", fillColor: "#10B981", fillOpacity: 0.6, weight: 1 }}>
          <Popup>
            <div className="mono text-xs">
              <b>Site ANFR — {s.operator}</b><br />
              {s.system}<br />{s.city} ({s.cp || s.dept})<br />
              ANFR {s.anfr_id} · {s.generation}
            </div>
          </Popup>
        </CircleMarker>
      ))}

      {gpsTrack.length > 1 && (
        <Polyline positions={gpsTrack.map((p) => [p.lat, p.lon])}
          pathOptions={{ color: "#007AFF", weight: 2, opacity: 0.5, dashArray: "4 4" }} />
      )}

      {points.map((p) => (
        <CircleMarker key={p.id} center={[p.lat, p.lon]} radius={p.source === "gps" ? 4 : 7}
          pathOptions={{ color: p.source === "gps" ? "#38BDF8" : "#007AFF",
            fillColor: p.source === "gps" ? "#38BDF8" : "#007AFF",
            fillOpacity: p.source === "gps" ? 0.5 : 0.9, weight: 2 }}>
          <Popup>
            <div className="mono text-xs">
              <b>{p.name}</b><br />{p.lat.toFixed(5)}, {p.lon.toFixed(5)}<br />{p.source}
            </div>
          </Popup>
        </CircleMarker>
      ))}

      {livePos && (
        <>
          {livePos.accuracy ? (
            <Circle center={[livePos.lat, livePos.lon]} radius={Math.min(livePos.accuracy, 500)}
              pathOptions={{ color: "#22D3EE", fillColor: "#22D3EE", fillOpacity: 0.08, weight: 1 }} />
          ) : null}
          <Marker position={[livePos.lat, livePos.lon]} icon={meIcon}>
            <Popup>
              <div className="mono text-xs">
                <b>Ma position (temps réel)</b><br />
                {livePos.lat.toFixed(6)}, {livePos.lon.toFixed(6)}<br />
                {livePos.accuracy ? `±${Math.round(livePos.accuracy)} m` : ""} · {livePos.source || "gps"}
              </div>
            </Popup>
          </Marker>
        </>
      )}

      {cells.filter((cl) => cl.est_lat && cl.est_lon).map((cl) => {
        const col = colorByKey ? (colorByKey[cl.cell_key] || "#71717A")
          : (securityByKey ? securityColor(securityByKey[cl.cell_key]) : operatorColor(cl.operator));
        return (
        <CircleMarker key={cl.cell_key} center={[cl.est_lat, cl.est_lon]}
          radius={5 + cl.confidence * 9}
          eventHandlers={{ click: () => onSelect && onSelect(cl.cell_key) }}
          pathOptions={{
            color: col,
            fillColor: col,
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
      );})}

      {threatFlags.filter((t) => t.lat && t.lon).map((t) => (
        <Marker key={`flag-${t.cell_key}`} position={[t.lat, t.lon]}
          icon={flagIcon(t.color, t.crit)}
          eventHandlers={{ click: () => onSelect && onSelect(t.cell_key) }}>
          <Popup>
            <div className="mono text-xs">
              <b style={{ color: t.color }}>{t.label} · score {t.score}</b><br />
              {t.operator} · CID {t.cell_id}<br />ARFCN {t.arfcn}
            </div>
          </Popup>
        </Marker>
      ))}
    </MapContainer>
  );
}
