import React, { useState, useEffect, useMemo } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { MapContainer, TileLayer, CircleMarker, Marker, Polyline, Polygon, Circle, Popup, useMap } from "react-leaflet";
import L from "leaflet";
import { api } from "@/lib/api";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Compass, Gear, Crosshair, Trash, WarningCircle, Target } from "@phosphor-icons/react";
import { toast } from "sonner";

const srcIcon = L.divIcon({ className: "", iconSize: [24, 24], iconAnchor: [12, 12],
  html: `<div style="width:24px;height:24px;border:2px solid #EF4444;border-radius:50%;box-shadow:0 0 12px rgba(239,68,68,.7);display:flex;align-items:center;justify-content:center"><div style="width:8px;height:8px;background:#EF4444;border-radius:50%"></div></div>` });

function rayEnd(lat, lon, azDeg, dist = 3000) {
  const ar = (azDeg * Math.PI) / 180;
  const dlat = (dist * Math.cos(ar)) / 111320;
  const dlon = (dist * Math.sin(ar)) / (111320 * Math.cos((lat * Math.PI) / 180));
  return [lat + dlat, lon + dlon];
}

// covariance error ellipse → lat/lon polygon. angleDeg = major-axis orientation
// from east (x) toward north (y), matching kraken.py compute_fix.
function ellipsePoly(lat, lon, aM, bM, angleDeg, steps = 48) {
  const th = (angleDeg * Math.PI) / 180;
  const cosT = Math.cos(th), sinT = Math.sin(th);
  const mlat = 111320, mlon = 111320 * Math.cos((lat * Math.PI) / 180);
  const pts = [];
  for (let i = 0; i < steps; i++) {
    const t = (2 * Math.PI * i) / steps;
    const x = aM * Math.cos(t), y = bM * Math.sin(t);   // metres in ellipse frame
    const xr = x * cosT - y * sinT;                     // east
    const yr = x * sinT + y * cosT;                     // north
    pts.push([lat + yr / mlat, lon + xr / mlon]);
  }
  return pts;
}

function Recenter({ center }) {
  const map = useMap();
  useEffect(() => { if (center) map.setView(center, map.getZoom() || 14); }, [center]); // eslint-disable-line
  return null;
}
function AutoSize() {
  const map = useMap();
  useEffect(() => { const t = setTimeout(() => map.invalidateSize({ animate: false }), 200); return () => clearTimeout(t); }, [map]);
  return null;
}

function KrakenMap({ bearings, fix }) {
  const rxPoints = useMemo(() => {
    const seen = {}; bearings.forEach((b) => { seen[`${b.lat.toFixed(5)},${b.lon.toFixed(5)}`] = [b.lat, b.lon]; });
    return Object.values(seen);
  }, [bearings]);
  const tri = fix?.triangulation;
  const tril = fix?.trilateration;
  const path = fix?.path || [];
  const center = tri ? [tri.lat, tri.lon] : (rxPoints[0] || [48.8566, 2.3522]);

  return (
    <MapContainer center={center} zoom={14} minZoom={3} maxZoom={19} className="h-full w-full">
      <TileLayer url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" attribution="&copy; OpenStreetMap" className="dark-tiles" maxZoom={19} keepBuffer={4} />
      <AutoSize />
      <Recenter center={tri ? [tri.lat, tri.lon] : null} />

      {path.length >= 2 && (
        <Polyline positions={path} pathOptions={{ color: "#3B82F6", weight: 2, opacity: 0.85, dashArray: "6 5" }} />
      )}

      {bearings.map((b) => {
        const end = rayEnd(b.lat, b.lon, b.azimuth);
        const op = Math.max(0.25, Math.min(0.9, b.confidence / 99));
        return <Polyline key={b.id} positions={[[b.lat, b.lon], end]}
          pathOptions={{ color: "#06B6D4", weight: 1.5, opacity: op, dashArray: "1 0" }} />;
      })}

      {rxPoints.map((p, i) => (
        <CircleMarker key={`rx-${i}`} center={p} radius={5}
          pathOptions={{ color: "#007AFF", fillColor: "#007AFF", fillOpacity: 0.9, weight: 2 }}>
          <Popup><div className="mono text-xs">Récepteur<br />{p[0].toFixed(5)}, {p[1].toFixed(5)}</div></Popup>
        </CircleMarker>
      ))}

      {tril && (
        <Circle center={[tril.lat, tril.lon]} radius={120}
          pathOptions={{ color: "#F59E0B", fillColor: "#F59E0B", fillOpacity: 0.12, weight: 1, dashArray: "4 4" }}>
          <Popup><div className="mono text-xs">Trilatération (RSSI)<br />{tril.lat.toFixed(6)}, {tril.lon.toFixed(6)}</div></Popup>
        </Circle>
      )}

      {tri && (
        <>
          {tri.ellipse ? (
            <Polygon positions={ellipsePoly(tri.lat, tri.lon, tri.ellipse.a_m, tri.ellipse.b_m, tri.ellipse.angle_deg)}
              pathOptions={{ color: "#EF4444", fillColor: "#EF4444", fillOpacity: 0.1, weight: 1.5, dashArray: "5 4" }} />
          ) : (tri.error_m > 0 && <Circle center={[tri.lat, tri.lon]} radius={Math.min(tri.error_m, 500)}
            pathOptions={{ color: "#EF4444", fillColor: "#EF4444", fillOpacity: 0.08, weight: 1 }} />)}
          <Marker position={[tri.lat, tri.lon]} icon={srcIcon}>
            <Popup><div className="mono text-xs"><b style={{ color: "#EF4444" }}>Source estimée (triangulation)</b><br />{tri.lat.toFixed(6)}, {tri.lon.toFixed(6)}<br />±{tri.error_m} m · {tri.n} relèvements{tri.ellipse ? <><br />Ellipse ~{tri.ellipse.a_m}×{tri.ellipse.b_m} m</> : null}</div></Popup>
          </Marker>
        </>
      )}
    </MapContainer>
  );
}

export default function Kraken() {
  const qc = useQueryClient();
  const [showCfg, setShowCfg] = useState(false);
  const [baseUrl, setBaseUrl] = useState("");
  const [minConf, setMinConf] = useState("4");
  const [hydrated, setHydrated] = useState(false);

  const { data: st } = useQuery({ queryKey: ["kraken"], queryFn: api.krakenStatus, refetchInterval: 2500 });
  const { data: bd } = useQuery({ queryKey: ["kraken-bearings"], queryFn: () => api.krakenBearings(400), refetchInterval: 2500 });

  useEffect(() => {
    if (st && !hydrated) { setBaseUrl(st.base_url || ""); setMinConf(String(st.min_confidence ?? 4)); setHydrated(true); }
  }, [st, hydrated]);

  const saveM = useMutation({
    mutationFn: (extra) => api.krakenConfig({ base_url: baseUrl, min_confidence: Number(minConf) || 0, ...extra }),
    onSuccess: () => { toast.success("Configuration KrakenSDR enregistrée"); qc.invalidateQueries({ queryKey: ["kraken"] }); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Erreur de configuration"),
  });
  const clearM = useMutation({
    mutationFn: api.krakenClear,
    onSuccess: () => { toast.info("Relèvements effacés"); qc.invalidateQueries({ queryKey: ["kraken"] }); qc.invalidateQueries({ queryKey: ["kraken-bearings"] }); },
  });

  const bearings = bd?.bearings || [];
  const fix = st?.fix || {};
  const installed = !!st?.installed;
  const polling = !!st?.polling;
  const tri = fix.triangulation;

  return (
    <div className="flex flex-col h-full min-h-0" data-testid="kraken-page">
      <div className="px-4 py-2.5 border-b border-border flex items-center gap-3 flex-wrap">
        <Compass size={16} className="text-primary" weight="duotone" />
        <span className="text-sm font-semibold">Radiogoniométrie KrakenSDR</span>
        <span data-testid="kraken-status" className={`text-[10px] mono px-1.5 py-0.5 rounded-sm border ${installed
          ? "border-signal-active/40 text-signal-active" : "border-border text-muted-foreground"}`}>
          {installed ? (polling ? "EN LIGNE · POLL" : "EN LIGNE") : "KrakenSDR hors ligne"}
        </span>
        <span className="text-[10px] mono text-muted-foreground">{bearings.length} relèvement(s)</span>
        <div className="ml-auto flex items-center gap-2">
          <span className="text-[11px] text-muted-foreground">Acquisition</span>
          <Switch data-testid="kraken-enable" checked={polling} onCheckedChange={(v) => saveM.mutate({ enabled: v })} />
          <Button data-testid="kraken-clear" size="sm" variant="outline" onClick={() => clearM.mutate()} disabled={clearM.isPending || bearings.length === 0}
            className="h-7 gap-1.5 rounded-sm text-[11px] border-signal-alert/50 text-signal-alert"><Trash size={13} /> Effacer</Button>
          <button data-testid="kraken-config-btn" onClick={() => setShowCfg((v) => !v)}
            className={`w-7 h-7 flex items-center justify-center rounded-sm border border-border hover:bg-white/5 transition-colors ${showCfg ? "text-primary" : "text-muted-foreground"}`}><Gear size={15} /></button>
        </div>
      </div>

      {showCfg && (
        <div className="px-4 py-3 border-b border-border bg-surface space-y-2" data-testid="kraken-config">
          <div className="flex items-end gap-3 flex-wrap">
            <div className="w-72">
              <label className="text-[9px] uppercase tracking-wider text-muted-foreground">URL krakensdr_doa (DOA_value.html)</label>
              <Input data-testid="kraken-base-url" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} placeholder="http://krakensdr.local:8081" className="h-9 rounded-sm text-xs mono mt-0.5" />
            </div>
            <div className="w-28">
              <label className="text-[9px] uppercase tracking-wider text-muted-foreground">Confiance min</label>
              <Input data-testid="kraken-min-conf" value={minConf} onChange={(e) => setMinConf(e.target.value)} className="h-9 rounded-sm text-xs mono mt-0.5" />
            </div>
            <Button data-testid="kraken-save" size="sm" onClick={() => saveM.mutate({})} disabled={saveM.isPending} className="h-9 rounded-sm">Enregistrer</Button>
          </div>
          <p className="text-[10px] text-muted-foreground">L'app poll le CSV <span className="mono">DOA_value.html</span> du KrakenSDR (angle, confiance, RSSI, lat/lon). Vous pouvez aussi pointer le « Full POST » du krakensdr_doa vers <span className="mono">/api/kraken/doa</span>. Matériel KrakenSDR requis (local).</p>
        </div>
      )}

      <div className="flex-1 flex min-h-0">
        {/* Map */}
        <div className="flex-1 min-w-0 relative" data-testid="kraken-map">
          <KrakenMap bearings={bearings} fix={fix} />
          {!installed && (
            <div className="absolute top-3 left-3 z-[500] bg-surface/90 border border-signal-alert/40 rounded-sm px-3 py-2 text-[11px] max-w-sm" data-testid="kraken-unavailable">
              <div className="flex items-center gap-1.5 text-signal-alert mono"><WarningCircle size={13} /> KrakenSDR hors ligne</div>
              <div className="text-muted-foreground mt-1">Configurez l'URL du krakensdr_doa (local). Les relèvements reçus via POST restent affichés et triangulés.</div>
            </div>
          )}
        </div>

        {/* Fix + bearings */}
        <div className="w-80 shrink-0 border-l border-border flex flex-col">
          <div className="p-3 border-b border-border space-y-2" data-testid="kraken-fix">
            <div className="text-[10px] uppercase tracking-wider text-muted-foreground flex items-center gap-1.5"><Target size={12} /> Localisation de la source</div>
            {tri ? (
              <div className="border border-signal-alert/40 bg-signal-alert/5 rounded-sm p-2.5">
                <div className="flex items-center gap-1.5 text-signal-alert text-xs font-semibold"><Crosshair size={13} /> Triangulation</div>
                <div className="mono text-sm text-foreground mt-1">{tri.lat.toFixed(6)}, {tri.lon.toFixed(6)}</div>
                <div className="mono text-[10px] text-muted-foreground mt-0.5">±{tri.error_m} m · {tri.n} relèvements · {fix.distinct_positions} position(s)</div>
                {tri.ellipse && <div className="mono text-[10px] text-muted-foreground">Ellipse d'incertitude ~{tri.ellipse.a_m}×{tri.ellipse.b_m} m @ {tri.ellipse.angle_deg}°</div>}
                <a data-testid="kraken-osm-link" href={`https://www.openstreetmap.org/?mlat=${tri.lat}&mlon=${tri.lon}#map=17/${tri.lat}/${tri.lon}`} target="_blank" rel="noreferrer" className="text-[10px] text-primary underline mt-1 inline-block">Ouvrir dans OpenStreetMap</a>
              </div>
            ) : (
              <div className="text-[11px] text-muted-foreground border border-border rounded-sm p-2.5">
                {fix.reason || "≥2 relèvements depuis des positions distinctes requis"} — déplacez le KrakenSDR pour croiser les azimuts.
              </div>
            )}
            {fix.trilateration && (
              <div className="border border-signal-warning/30 rounded-sm p-2 text-[10px] mono">
                <span className="text-signal-warning">Trilatération (RSSI)</span> · {fix.trilateration.lat.toFixed(5)}, {fix.trilateration.lon.toFixed(5)}
              </div>
            )}
            {(fix.path?.length || 0) >= 2 && (
              <div className="text-[10px] mono text-muted-foreground flex items-center gap-1.5" data-testid="kraken-path">
                <span className="inline-block w-4 border-t-2 border-dashed" style={{ borderColor: "#3B82F6" }} /> Piste GPS récepteur · {fix.path.length} points
              </div>
            )}
          </div>
          <div className="px-3 py-2 border-b border-border text-[10px] uppercase tracking-wider text-muted-foreground">Relèvements ({bearings.length})</div>
          <ScrollArea className="flex-1">
            <div className="p-2 space-y-1" data-testid="kraken-bearings">
              {bearings.length === 0 ? (
                <div className="text-[11px] text-muted-foreground text-center py-8">Aucun relèvement. Activez l'acquisition ou POSTez des DoA.</div>
              ) : (
                bearings.slice().reverse().slice(0, 80).map((b) => (
                  <div key={b.id} className="mono text-[10px] flex items-center gap-2 border border-border/40 rounded-sm px-2 py-1">
                    <Compass size={11} className="text-signal-active shrink-0" />
                    <span className="text-foreground font-semibold">{b.azimuth.toFixed(1)}°</span>
                    <span className="text-muted-foreground">conf {b.confidence.toFixed(0)}</span>
                    <span className="text-muted-foreground">{b.rssi.toFixed(0)}dB</span>
                    <span className="text-muted-foreground ml-auto">{b.lat.toFixed(4)},{b.lon.toFixed(4)}</span>
                  </div>
                ))
              )}
            </div>
          </ScrollArea>
        </div>
      </div>
    </div>
  );
}
