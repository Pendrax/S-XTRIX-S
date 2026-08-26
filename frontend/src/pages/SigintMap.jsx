import React, { useState, useMemo } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { MapContainer, TileLayer, CircleMarker, Marker, Circle, Popup, useMap } from "react-leaflet";
import L from "leaflet";
import { api } from "@/lib/api";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Crosshair, Target, Trash, WarningCircle, Play } from "@phosphor-icons/react";
import { toast } from "sonner";

const PROTO = {
  gsm: { label: "GSM / BTS", color: "#06B6D4" },
  wifi: { label: "WiFi", color: "#A855F7" },
  ble: { label: "Bluetooth LE", color: "#3B82F6" },
  pmr: { label: "PMR-446", color: "#F59E0B" },
  unknown: { label: "Autre", color: "#94A3B8" },
};
const pcolor = (p) => (PROTO[p] || PROTO.unknown).color;

const srcIcon = L.divIcon({ className: "", iconSize: [24, 24], iconAnchor: [12, 12],
  html: `<div style="width:24px;height:24px;border:2px solid #EF4444;border-radius:50%;box-shadow:0 0 12px rgba(239,68,68,.7);display:flex;align-items:center;justify-content:center"><div style="width:8px;height:8px;background:#EF4444;border-radius:50%"></div></div>` });

function AutoSize() {
  const map = useMap();
  React.useEffect(() => { const t = setTimeout(() => map.invalidateSize({ animate: false }), 200); return () => clearTimeout(t); }, [map]);
  return null;
}

function SigMap({ dets, tri }) {
  const positioned = dets.filter((d) => d.lat != null && d.lon != null);
  const center = tri?.available ? [tri.lat, tri.lon] : (positioned[0] ? [positioned[0].lat, positioned[0].lon] : [48.8566, 2.3522]);
  return (
    <MapContainer center={center} zoom={14} minZoom={3} maxZoom={19} className="h-full w-full">
      <TileLayer url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" attribution="&copy; OpenStreetMap" className="dark-tiles" maxZoom={19} keepBuffer={4} />
      <AutoSize />
      {positioned.map((d) => (
        <CircleMarker key={d.id} center={[d.lat, d.lon]} radius={d.suspicious ? 8 : 5}
          pathOptions={{ color: d.suspicious ? "#EF4444" : pcolor(d.protocol), fillColor: pcolor(d.protocol), fillOpacity: 0.7, weight: d.suspicious ? 3 : 1.5 }}>
          <Popup><div className="mono text-xs">
            <b style={{ color: pcolor(d.protocol) }}>{(PROTO[d.protocol] || PROTO.unknown).label}</b><br />
            {d.name || "—"}<br />
            {d.freq_mhz ? `${d.freq_mhz} MHz ` : ""}{d.rssi != null ? `· ${Math.round(d.rssi)} dBm` : ""}
            {d.suspicious && <><br /><span style={{ color: "#EF4444" }}>⚠ {d.reason || "suspect"}</span></>}
          </div></Popup>
        </CircleMarker>
      ))}
      {tri?.available && (
        <>
          {tri.error_m > 0 && <Circle center={[tri.lat, tri.lon]} radius={Math.min(tri.error_m, 800)}
            pathOptions={{ color: "#EF4444", fillColor: "#EF4444", fillOpacity: 0.08, weight: 1 }} />}
          <Marker position={[tri.lat, tri.lon]} icon={srcIcon}>
            <Popup><div className="mono text-xs"><b style={{ color: "#EF4444" }}>Émetteur trilatéré</b><br />{tri.key}<br />{tri.lat.toFixed(6)}, {tri.lon.toFixed(6)}<br />±{tri.error_m} m · {tri.positions} positions</div></Popup>
          </Marker>
        </>
      )}
    </MapContainer>
  );
}

export default function SigintMap() {
  const qc = useQueryClient();
  const [plugin, setPlugin] = useState("wifi_scan");
  const [lat, setLat] = useState("");
  const [lon, setLon] = useState("");
  const [filter, setFilter] = useState("all");
  const [triKey, setTriKey] = useState("");
  const [tri, setTri] = useState(null);

  const { data: pl } = useQuery({ queryKey: ["sigint-plugins"], queryFn: api.sigintPlugins, refetchInterval: 8000 });
  const { data: dd } = useQuery({ queryKey: ["sigint-dets", filter], queryFn: () => api.sigintDetections({ limit: 500, protocol: filter === "all" ? undefined : filter }), refetchInterval: 3000 });

  const dets = dd?.detections || [];
  const plugins = pl?.plugins || [];
  const curPlugin = plugins.find((p) => p.id === plugin);
  const anyAvail = plugins.some((p) => p.available);

  const emitters = useMemo(() => {
    const m = {};
    (dd?.detections || []).forEach((d) => {
      if (!d.name) return;
      const k = `${d.protocol}||${d.name}`;
      m[k] = m[k] || { protocol: d.protocol, name: d.name, positions: new Set() };
      if (d.lat != null && d.lon != null && d.rssi != null) m[k].positions.add(`${d.lat.toFixed(5)},${d.lon.toFixed(5)}`);
    });
    return Object.entries(m).map(([k, v]) => ({ key: k, protocol: v.protocol, name: v.name, positions: v.positions.size }))
      .sort((a, b) => b.positions - a.positions);
  }, [dd]);

  const scanM = useMutation({
    mutationFn: () => api.sigintScan({ plugin, params: { lat: lat ? Number(lat) : undefined, lon: lon ? Number(lon) : undefined } }),
    onSuccess: (r) => { toast.success(`${r.count} détection(s) — ${r.plugin}`); qc.invalidateQueries({ queryKey: ["sigint-dets"] }); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Scan impossible"),
  });
  const clearM = useMutation({ mutationFn: api.sigintClear, onSuccess: () => { toast.info("Détections effacées"); setTri(null); qc.invalidateQueries({ queryKey: ["sigint-dets"] }); } });
  const triM = useMutation({
    mutationFn: () => { const [protocol, name] = triKey.split("||"); return api.sigintTriangulate({ protocol, key: name }); },
    onSuccess: (r) => { setTri(r); r.available ? toast.success(`Émetteur localisé ±${r.error_m} m`) : toast.warning(r.reason || "Triangulation indisponible"); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Triangulation impossible"),
  });

  return (
    <div className="flex flex-col h-full min-h-0" data-testid="sigint-page">
      <div className="px-4 py-2.5 border-b border-border flex items-center gap-3 flex-wrap">
        <Crosshair size={16} className="text-primary" weight="duotone" />
        <span className="text-sm font-semibold">SIGINT / RF Map</span>
        <span data-testid="sigint-count" className="text-[10px] mono text-muted-foreground">{dets.length} détection(s)</span>
        <div className="ml-auto flex items-center gap-2">
          <Button data-testid="sigint-clear" size="sm" variant="outline" onClick={() => clearM.mutate()} disabled={clearM.isPending || dets.length === 0}
            className="h-7 gap-1.5 rounded-sm text-[11px] border-signal-alert/50 text-signal-alert"><Trash size={13} /> Effacer</Button>
        </div>
      </div>

      {/* Scan controls */}
      <div className="px-4 py-3 border-b border-border bg-surface flex items-end gap-3 flex-wrap" data-testid="sigint-controls">
        <div className="w-52">
          <label className="text-[9px] uppercase tracking-wider text-muted-foreground">Plugin de scan</label>
          <Select value={plugin} onValueChange={setPlugin}>
            <SelectTrigger data-testid="sigint-plugin" className="h-9 mt-0.5 rounded-sm text-xs bg-surface border-border"><SelectValue /></SelectTrigger>
            <SelectContent className="bg-surface-elevated border-border">
              {plugins.map((p) => <SelectItem key={p.id} value={p.id} className="text-xs">{p.label}{p.available ? "" : " · indispo"}</SelectItem>)}
            </SelectContent>
          </Select>
        </div>
        <div className="w-28"><label className="text-[9px] uppercase tracking-wider text-muted-foreground">Lat (option)</label>
          <Input data-testid="sigint-lat" value={lat} onChange={(e) => setLat(e.target.value)} placeholder="48.8566" className="h-9 rounded-sm text-xs mono mt-0.5" /></div>
        <div className="w-28"><label className="text-[9px] uppercase tracking-wider text-muted-foreground">Lon (option)</label>
          <Input data-testid="sigint-lon" value={lon} onChange={(e) => setLon(e.target.value)} placeholder="2.3522" className="h-9 rounded-sm text-xs mono mt-0.5" /></div>
        <Button data-testid="sigint-scan-btn" onClick={() => scanM.mutate()} disabled={scanM.isPending || !curPlugin?.available}
          className="h-9 gap-1.5 rounded-sm"><Play size={15} weight="fill" /> Scanner</Button>
        {!curPlugin?.available && <span className="text-[10px] mono text-signal-alert flex items-center gap-1" data-testid="sigint-plugin-gated"><WarningCircle size={12} /> Matériel/outil requis (local)</span>}
      </div>

      <div className="flex-1 flex min-h-0">
        <div className="flex-1 min-w-0 relative" data-testid="sigint-map">
          <SigMap dets={dets} tri={tri} />
          {!anyAvail && dets.length === 0 && (
            <div className="absolute top-3 left-3 z-[500] bg-surface/90 border border-border rounded-sm px-3 py-2 text-[11px] max-w-sm" data-testid="sigint-gated">
              <div className="flex items-center gap-1.5 text-signal-warning mono"><WarningCircle size={13} /> Scanners hors ligne</div>
              <div className="text-muted-foreground mt-1">Les plugins (rtl_power / WiFi / Bluetooth) nécessitent le matériel local. Les détections ingérées via l'API restent affichées, colorées et triangulables.</div>
            </div>
          )}
        </div>

        {/* Right panel */}
        <div className="w-80 shrink-0 border-l border-border flex flex-col">
          {/* legend / protocol filter */}
          <div className="p-3 border-b border-border flex flex-wrap gap-2" data-testid="sigint-legend">
            {Object.entries(PROTO).map(([k, v]) => (
              <button key={k} data-testid={`sigint-filter-${k}`} onClick={() => setFilter(filter === k ? "all" : k)}
                className={`flex items-center gap-1 text-[10px] mono px-1.5 py-0.5 rounded-sm border ${filter === k ? "border-white/40 text-foreground" : "border-border text-muted-foreground"}`}>
                <span className="w-2 h-2 rounded-full" style={{ background: v.color }} /> {v.label}
              </button>
            ))}
          </div>

          {/* triangulation */}
          <div className="p-3 border-b border-border space-y-2" data-testid="sigint-triangulate">
            <div className="text-[10px] uppercase tracking-wider text-muted-foreground flex items-center gap-1.5"><Target size={12} /> Triangulation RSSI d'un émetteur</div>
            <Select value={triKey} onValueChange={setTriKey}>
              <SelectTrigger data-testid="sigint-emitter" className="h-9 rounded-sm text-xs bg-surface border-border"><SelectValue placeholder="Choisir un émetteur…" /></SelectTrigger>
              <SelectContent className="bg-surface-elevated border-border max-h-64">
                {emitters.length === 0 ? <div className="px-2 py-2 text-[11px] text-muted-foreground">Aucun émetteur</div> :
                  emitters.map((e) => <SelectItem key={e.key} value={e.key} className="text-xs">{e.name} ({e.positions} pos)</SelectItem>)}
              </SelectContent>
            </Select>
            <Button data-testid="sigint-triangulate-btn" size="sm" onClick={() => triM.mutate()} disabled={!triKey || triM.isPending} className="h-8 w-full rounded-sm">Trianguler</Button>
            {tri && (tri.available ? (
              <div className="border border-signal-alert/40 bg-signal-alert/5 rounded-sm p-2 text-[11px]" data-testid="sigint-tri-result">
                <div className="mono text-foreground">{tri.lat.toFixed(6)}, {tri.lon.toFixed(6)}</div>
                <div className="mono text-[10px] text-muted-foreground">±{tri.error_m} m · {tri.positions} positions · {tri.samples} échantillons</div>
              </div>
            ) : (
              <div className="text-[10px] text-muted-foreground" data-testid="sigint-tri-result">{tri.reason} ({tri.positions || 0} position(s))</div>
            ))}
          </div>

          {/* detection list */}
          <div className="px-3 py-2 border-b border-border text-[10px] uppercase tracking-wider text-muted-foreground">Détections ({dets.length})</div>
          <ScrollArea className="flex-1">
            <div className="p-2 space-y-1" data-testid="sigint-list">
              {dets.length === 0 ? (
                <div className="text-[11px] text-muted-foreground text-center py-8">Aucune détection. Lancez un scan (local) ou ingérez via l'API.</div>
              ) : dets.slice(0, 200).map((d) => (
                <div key={d.id} data-testid={`sigint-det-${d.id}`} className={`mono text-[10px] flex items-center gap-2 border rounded-sm px-2 py-1 ${d.suspicious ? "border-signal-alert/50 bg-signal-alert/5" : "border-border/40"}`}>
                  <span className="w-2 h-2 rounded-full shrink-0" style={{ background: pcolor(d.protocol) }} />
                  <span className="text-foreground truncate max-w-[110px]">{d.name || "—"}</span>
                  {d.freq_mhz && <span className="text-muted-foreground">{d.freq_mhz}MHz</span>}
                  {d.rssi != null && <span className="text-muted-foreground">{Math.round(d.rssi)}dB</span>}
                  {d.suspicious && <span className="text-signal-alert ml-auto" title={d.reason}>⚠</span>}
                </div>
              ))}
            </div>
          </ScrollArea>
        </div>
      </div>
    </div>
  );
}
