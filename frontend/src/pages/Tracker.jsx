import React, { useEffect, useMemo, useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  MapContainer, TileLayer, CircleMarker, Circle, Polygon, Polyline, Popup,
  useMap, useMapEvents,
} from "react-leaflet";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Crosshair, AirplaneTilt, Boat, IdentificationCard, WaveSine, Compass,
  Target, Lock, LockKeyOpen, Brain, MapPinLine, Trash, Plus, Path, ShieldWarning,
  StackSimple, CircleNotch,
} from "@phosphor-icons/react";

const KIND = {
  aircraft: { label: "Aéronef", icon: AirplaneTilt, color: "#22D3EE" },
  ship: { label: "Navire", icon: Boat, color: "#38BDF8" },
  cellular: { label: "Cellulaire", icon: IdentificationCard, color: "#A78BFA" },
  bts: { label: "Rogue BTS", icon: ShieldWarning, color: "#F97316" },
  rf: { label: "Émetteur RF", icon: WaveSine, color: "#34D399" },
};
const SOURCE = {
  adsb: "ADS-B", ais: "AIS", sigint: "SIGINT", rogue_bts: "Rogue BTS",
  tmsi: "TMSI", kraken: "KrakenSDR", manual: "Manuel",
};
const SEV_COLOR = { critical: "#EF4444", high: "#F97316", warning: "#F59E0B", info: "#22D3EE" };
const SEV_LABEL = { critical: "CRITIQUE", high: "ÉLEVÉ", warning: "MODÉRÉ", info: "INFO" };

const fmtT = (ts) => (ts ? new Date(ts * 1000).toLocaleTimeString() : "—");
const trackColor = (t, mode) =>
  mode === "kind" ? (KIND[t.kind]?.color || "#94A3B8") : (SEV_COLOR[t.severity] || "#22D3EE");

function AutoSize() {
  const map = useMap();
  useEffect(() => {
    const inv = () => map.invalidateSize({ animate: false });
    const t0 = setTimeout(inv, 150);
    const t1 = setTimeout(inv, 600);
    window.addEventListener("resize", inv);
    return () => { clearTimeout(t0); clearTimeout(t1); window.removeEventListener("resize", inv); };
  }, [map]);
  return null;
}

function ClickCatcher({ active, onPick }) {
  useMapEvents({ click(e) { if (active) onPick(e.latlng); } });
  return null;
}

function FadingTrail({ trail, color }) {
  if (!trail || trail.length < 2) return null;
  const segs = [];
  for (let i = 0; i < trail.length - 1; i++) {
    const op = 0.12 + 0.55 * (i / (trail.length - 1));
    segs.push(
      <Polyline key={i} positions={[trail[i], trail[i + 1]]}
        pathOptions={{ color, weight: 2, opacity: op }} />
    );
  }
  return <>{segs}</>;
}

function StatTile({ label, value, color, testid }) {
  return (
    <div className="border border-border rounded-sm px-3 py-1.5 bg-surface flex items-center justify-between" data-testid={testid}>
      <span className="text-[10px] uppercase tracking-wider text-muted-foreground">{label}</span>
      <span className="mono text-lg font-bold" style={{ color: value ? color : undefined }}>{value}</span>
    </div>
  );
}

export default function Tracker() {
  const qc = useQueryClient();
  const [colorMode, setColorMode] = useState("threat");
  const [kindFilter, setKindFilter] = useState("all");
  const [selectedId, setSelectedId] = useState(null);
  const [tab, setTab] = useState("tracks");        // tracks | zones
  const [aiResult, setAiResult] = useState(null);
  // zone builder
  const [zoneName, setZoneName] = useState("");
  const [zoneRadius, setZoneRadius] = useState(500);
  const [zoneAlertOn, setZoneAlertOn] = useState("both");
  const [placing, setPlacing] = useState(false);
  const [pendingCenter, setPendingCenter] = useState(null);

  const { data } = useQuery({ queryKey: ["tracker-state"], queryFn: api.trackerState, refetchInterval: 3000 });
  const stats = data?.stats || { by_kind: {}, by_source: {}, by_severity: {}, total: 0, locked: 0, fused_groups: 0, predicting: 0 };
  const allTracks = data?.tracks || [];
  const zones = data?.zones || [];
  const events = data?.events || [];
  const fused = data?.fused || {};

  const tracks = useMemo(
    () => (kindFilter === "all" ? allTracks : allTracks.filter((t) => t.kind === kindFilter)),
    [allTracks, kindFilter]
  );
  const selected = allTracks.find((t) => t.id === selectedId) || null;
  const bySev = stats.by_severity || {};
  const center = selected ? [selected.lat, selected.lon]
    : (tracks[0] ? [tracks[0].lat, tracks[0].lon] : [48.8566, 2.3522]);

  useEffect(() => { setAiResult(null); }, [selectedId]);

  const lockMut = useMutation({
    mutationFn: ({ id, locked }) => api.trackerLock(id, locked),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["tracker-state"] }); },
  });
  const analyzeMut = useMutation({
    mutationFn: (id) => api.trackerAnalyze(id),
    onSuccess: (r) => setAiResult(r?.reply || "—"),
    onError: (e) => toast.error(e?.response?.data?.detail || "Analyse IA indisponible (Ollama local requis)"),
  });
  const addZoneMut = useMutation({
    mutationFn: (body) => api.trackerAddZone(body),
    onSuccess: () => {
      toast.success("Zone créée");
      setPendingCenter(null); setPlacing(false); setZoneName("");
      qc.invalidateQueries({ queryKey: ["tracker-state"] });
    },
    onError: (e) => toast.error(e?.response?.data?.detail || "Création de zone impossible"),
  });
  const delZoneMut = useMutation({
    mutationFn: (zid) => api.trackerDelZone(zid),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["tracker-state"] }),
  });
  const clearMut = useMutation({
    mutationFn: () => api.trackerClear(),
    onSuccess: () => { setSelectedId(null); qc.invalidateQueries({ queryKey: ["tracker-state"] }); },
  });

  const createZone = () => {
    if (!pendingCenter) { toast.error("Cliquez sur la carte pour placer le centre de la zone"); return; }
    addZoneMut.mutate({
      type: "circle", name: zoneName || "Zone", lat: pendingCenter.lat, lon: pendingCenter.lng,
      radius_m: Number(zoneRadius) || 500, alert_on: zoneAlertOn, severity: "warning",
    });
  };

  const critical = (bySev.critical || 0) + (bySev.high || 0);

  return (
    <div className="flex h-full min-h-0" data-testid="tracker-page">
      {/* ---- Map column ---- */}
      <div className="flex-1 flex flex-col min-w-0">
        <div className="px-4 py-2.5 border-b border-border flex items-center gap-3 flex-wrap">
          <Target size={16} weight={critical ? "fill" : "regular"} className={critical ? "text-signal-alert" : "text-primary"} />
          <span className="text-sm font-semibold">Suivi tactique unifié</span>
          <span data-testid="trk-live-badge"
            className="text-[10px] mono px-1.5 py-0.5 rounded-sm border border-signal-active/40 text-signal-active flex items-center gap-1">
            <span className="w-1.5 h-1.5 rounded-full bg-signal-active animate-pulse" /> LIVE
          </span>
          {stats.fused_groups > 0 && (
            <span data-testid="trk-fused-badge"
              className="text-[10px] mono px-1.5 py-0.5 rounded-sm border border-primary/40 text-primary flex items-center gap-1">
              <StackSimple size={11} weight="fill" /> {stats.fused_groups} fusion(s)
            </span>
          )}
          {/* color mode toggle */}
          <div className="ml-auto flex items-center gap-1 text-[10px] mono">
            <button data-testid="color-mode-threat" onClick={() => setColorMode("threat")}
              className={`px-2 py-1 rounded-sm border ${colorMode === "threat" ? "border-primary text-primary" : "border-border text-muted-foreground"}`}>Menace</button>
            <button data-testid="color-mode-kind" onClick={() => setColorMode("kind")}
              className={`px-2 py-1 rounded-sm border ${colorMode === "kind" ? "border-primary text-primary" : "border-border text-muted-foreground"}`}>Type</button>
          </div>
        </div>

        {/* stats strip */}
        <div className="px-4 py-2 border-b border-border grid grid-cols-6 gap-2" data-testid="trk-stats">
          <StatTile testid="trk-stat-total" label="Pistes" value={stats.total} color="#E5E7EB" />
          <StatTile testid="trk-stat-locked" label="Verrou" value={stats.locked} color="#EF4444" />
          <StatTile testid="trk-stat-pred" label="Prédites" value={stats.predicting} color="#22D3EE" />
          <StatTile testid="trk-stat-crit" label="Critiques" value={bySev.critical || 0} color={SEV_COLOR.critical} />
          <StatTile testid="trk-stat-high" label="Élevées" value={bySev.high || 0} color={SEV_COLOR.high} />
          <StatTile testid="trk-stat-fused" label="Fusions" value={stats.fused_groups} color="#3B82F6" />
        </div>

        {/* kind filter */}
        <div className="px-4 py-1.5 border-b border-border flex items-center gap-1.5 flex-wrap" data-testid="trk-kind-filter">
          <button onClick={() => setKindFilter("all")} data-testid="kind-all"
            className={`text-[10px] mono px-2 py-0.5 rounded-sm border ${kindFilter === "all" ? "border-primary text-primary" : "border-border text-muted-foreground"}`}>
            Tout ({allTracks.length})
          </button>
          {Object.entries(KIND).map(([k, m]) => {
            const Ic = m.icon; const n = stats.by_kind?.[k] || 0;
            return (
              <button key={k} onClick={() => setKindFilter(k)} data-testid={`kind-${k}`}
                className={`text-[10px] mono px-2 py-0.5 rounded-sm border flex items-center gap-1 ${kindFilter === k ? "border-primary text-primary" : "border-border text-muted-foreground"}`}>
                <Ic size={11} style={{ color: m.color }} /> {m.label} ({n})
              </button>
            );
          })}
        </div>

        <div className="flex-1 min-h-0 relative">
          <MapContainer center={center} zoom={11} minZoom={3} maxZoom={19} className="h-full w-full" zoomControl={true}>
            <TileLayer url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
              attribution="&copy; OpenStreetMap" className="dark-tiles"
              maxZoom={19} maxNativeZoom={19} keepBuffer={4} />
            <AutoSize />
            <ClickCatcher active={placing} onPick={(ll) => setPendingCenter(ll)} />

            {/* geofence zones */}
            {zones.map((z) => z.type === "circle" ? (
              <Circle key={z.id} center={[z.lat, z.lon]} radius={z.radius_m}
                pathOptions={{ color: z.color || "#F59E0B", fillColor: z.color || "#F59E0B", fillOpacity: 0.06, weight: 1.5, dashArray: "5 5" }}>
                <Popup><div className="mono text-xs"><b>Zone · {z.name}</b><br />rayon {Math.round(z.radius_m)} m · alerte {z.alert_on}</div></Popup>
              </Circle>
            ) : (
              <Polygon key={z.id} positions={z.points}
                pathOptions={{ color: z.color || "#F59E0B", fillColor: z.color || "#F59E0B", fillOpacity: 0.06, weight: 1.5, dashArray: "5 5" }}>
                <Popup><div className="mono text-xs"><b>Zone · {z.name}</b></div></Popup>
              </Polygon>
            ))}

            {/* pending zone preview */}
            {pendingCenter && (
              <Circle center={[pendingCenter.lat, pendingCenter.lng]} radius={Number(zoneRadius) || 500}
                pathOptions={{ color: "#22D3EE", fillColor: "#22D3EE", fillOpacity: 0.08, weight: 1.5, dashArray: "3 5" }} />
            )}

            {/* tracks */}
            {tracks.map((t) => {
              const col = trackColor(t, colorMode);
              const isSel = t.id === selectedId;
              return (
                <React.Fragment key={t.id}>
                  <FadingTrail trail={t.trail} color={col} />
                  {t.predicted && (
                    <>
                      <Polyline positions={[[t.lat, t.lon], [t.predicted.lat, t.predicted.lon]]}
                        pathOptions={{ color: t.predicted_intrusion ? "#EF4444" : col,
                          weight: t.predicted_intrusion ? 2.5 : 1.5,
                          opacity: 0.9, dashArray: "4 4" }} />
                      <CircleMarker center={[t.predicted.lat, t.predicted.lon]}
                        radius={t.predicted_intrusion ? 6 : 4}
                        pathOptions={{ color: t.predicted_intrusion ? "#EF4444" : col,
                          fillColor: t.predicted_intrusion ? "#EF4444" : "transparent",
                          fillOpacity: t.predicted_intrusion ? 0.5 : 0, weight: 1.5, dashArray: "2 2" }} />
                    </>
                  )}
                  {(t.locked || isSel) && (
                    <CircleMarker center={[t.lat, t.lon]} radius={isSel ? 15 : 13}
                      pathOptions={{ color: t.locked ? "#EF4444" : col, fillColor: "transparent", weight: 1.5, dashArray: "3 3" }} />
                  )}
                  <CircleMarker center={[t.lat, t.lon]}
                    radius={t.severity === "critical" ? 9 : 7}
                    pathOptions={{ color: col, fillColor: col, fillOpacity: 0.75, weight: 2 }}
                    eventHandlers={{ click: () => { setSelectedId(t.id); setTab("tracks"); } }}>
                    <Popup>
                      <div className="mono text-xs">
                        <b style={{ color: col }}>{KIND[t.kind]?.label || t.kind} · {t.label}</b><br />
                        {SOURCE[t.source] || t.source} · {SEV_LABEL[t.severity]}<br />
                        {t.speed_kmh > 0 ? <>vitesse {t.speed_kmh} km/h · cap {t.heading ?? "—"}°<br /></> : null}
                        {t.predicted ? <span style={{ opacity: 0.8 }}>prédiction T+{t.predicted.horizon_s}s affichée</span> : "immobile / peu de points"}
                      </div>
                    </Popup>
                  </CircleMarker>
                </React.Fragment>
              );
            })}
          </MapContainer>

          {placing && (
            <div className="absolute top-3 left-1/2 -translate-x-1/2 z-[500] bg-surface-elevated border border-primary/50 rounded-sm px-3 py-1.5 text-[11px] mono text-primary" data-testid="trk-placing-hint">
              Cliquez sur la carte pour placer le centre de la zone
            </div>
          )}
          {stats.predicted_intrusions > 0 && (
            <div className="absolute top-3 left-1/2 -translate-x-1/2 z-[500] bg-signal-alert/15 border border-signal-alert/60 rounded-sm px-3 py-1.5 text-[11px] mono text-signal-alert flex items-center gap-2 animate-pulse" data-testid="trk-pred-banner">
              <Target size={14} weight="fill" /> {stats.predicted_intrusions} intrusion(s) prédite(s) — piste verrouillée en approche de zone
            </div>
          )}
          {tracks.length === 0 && (
            <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
              <div className="text-center text-muted-foreground bg-surface/85 border border-border rounded-sm px-4 py-3" data-testid="trk-map-empty">
                <MapPinLine size={26} className="mx-auto mb-2 opacity-50" />
                <p className="text-xs">Aucune piste active</p>
                <p className="text-[10px] mt-0.5">Les cibles ADS-B / AIS / TMSI / SIGINT / Rogue BTS / KrakenSDR apparaîtront ici dès qu'un capteur réel les fournit.</p>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* ---- Right column ---- */}
      <div className="w-96 shrink-0 border-l border-border flex flex-col" data-testid="trk-side">
        <div className="px-3 h-11 shrink-0 flex items-center gap-1 border-b border-border">
          <button data-testid="tab-tracks" onClick={() => setTab("tracks")}
            className={`text-[11px] mono px-2.5 py-1 rounded-sm flex items-center gap-1 ${tab === "tracks" ? "bg-white/10 text-foreground" : "text-muted-foreground hover:text-foreground"}`}>
            <Crosshair size={13} /> Pistes
          </button>
          <button data-testid="tab-zones" onClick={() => setTab("zones")}
            className={`text-[11px] mono px-2.5 py-1 rounded-sm flex items-center gap-1 ${tab === "zones" ? "bg-white/10 text-foreground" : "text-muted-foreground hover:text-foreground"}`}>
            <Path size={13} /> Zones ({zones.length})
          </button>
          <button data-testid="trk-clear-btn" onClick={() => clearMut.mutate()}
            title="Vider les pistes" className="ml-auto text-[10px] mono px-2 py-1 rounded-sm border border-border text-muted-foreground hover:text-signal-alert hover:border-signal-alert/50 flex items-center gap-1">
            <Trash size={12} /> Vider
          </button>
        </div>

        {tab === "tracks" ? (
          <ScrollArea className="flex-1">
            {/* selected detail sheet */}
            {selected && (
              <div className="border-b border-border bg-surface/60 p-3 space-y-2" data-testid="trk-detail">
                <div className="flex items-center gap-2">
                  {(() => { const Ic = KIND[selected.kind]?.icon || Crosshair; return <Ic size={16} style={{ color: trackColor(selected, colorMode) }} />; })()}
                  <span className="text-sm font-semibold truncate">{selected.label}</span>
                  <span className="text-[9px] mono px-1 py-0.5 rounded-sm ml-auto" style={{ color: SEV_COLOR[selected.severity], borderColor: SEV_COLOR[selected.severity] + "66", border: "1px solid" }}>{SEV_LABEL[selected.severity]}</span>
                </div>
                <div className="grid grid-cols-2 gap-1.5 text-[10px] mono">
                  <Field label="Type" value={KIND[selected.kind]?.label || selected.kind} />
                  <Field label="Source" value={SOURCE[selected.source] || selected.source} />
                  <Field label="Position" value={`${selected.lat.toFixed(5)}, ${selected.lon.toFixed(5)}`} />
                  {selected.alt_ft != null && <Field label="Altitude" value={`${Math.round(selected.alt_ft)} ft`} />}
                  <Field label="Vitesse (KF)" value={`${selected.speed_kmh} km/h`} />
                  <Field label="Cap (KF)" value={selected.heading != null ? `${selected.heading}°` : "—"} />
                  {selected.reported_speed != null && <Field label="Vit. capteur" value={`${(selected.reported_speed * 3.6).toFixed(0)} km/h`} />}
                  <Field label="Points piste" value={selected.trail_len} />
                  <Field label="Vu il y a" value={`${selected.age_s}s`} />
                  {selected.error_m != null && <Field label="Incertitude" value={`±${selected.error_m} m`} />}
                </div>
                {selected.predicted && (
                  <div className="text-[10px] mono text-primary flex items-center gap-1" data-testid="trk-detail-pred">
                    <Compass size={12} /> Prédiction T+{selected.predicted.horizon_s}s : {selected.predicted.lat.toFixed(5)}, {selected.predicted.lon.toFixed(5)}
                  </div>
                )}
                {selected.predicted_intrusion && (
                  <div className="text-[10px] mono text-signal-alert flex items-center gap-1 border border-signal-alert/50 bg-signal-alert/10 rounded-sm px-2 py-1" data-testid="trk-detail-intrusion">
                    <Target size={12} weight="fill" /> INTRUSION PRÉDITE → zone « {selected.predicted_intrusion.zone_name} »
                    {selected.predicted_intrusion.eta_s != null ? ` · ETA ~${Math.round(selected.predicted_intrusion.eta_s)} s` : ""}
                  </div>
                )}
                {selected.group_id && (
                  <div className="text-[10px] mono text-blue-400 flex items-center gap-1" data-testid="trk-detail-fused">
                    <StackSimple size={12} /> Fusion #{selected.group_id} : {(fused[String(selected.group_id)] || []).length} capteurs corrélés
                  </div>
                )}
                <div className="flex items-center gap-1.5 pt-0.5">
                  <Button size="sm" data-testid="trk-lock-btn"
                    onClick={() => lockMut.mutate({ id: selected.id, locked: !selected.locked })}
                    className={`h-7 text-[11px] flex-1 ${selected.locked ? "bg-signal-alert/20 text-signal-alert hover:bg-signal-alert/30" : ""}`}
                    variant={selected.locked ? "secondary" : "default"}>
                    {selected.locked ? <><LockKeyOpen size={13} className="mr-1" /> Déverrouiller</> : <><Lock size={13} className="mr-1" /> Verrouiller</>}
                  </Button>
                  <Button size="sm" variant="secondary" data-testid="trk-ai-btn"
                    disabled={analyzeMut.isPending}
                    onClick={() => analyzeMut.mutate(selected.id)} className="h-7 text-[11px] flex-1">
                    {analyzeMut.isPending ? <CircleNotch size={13} className="mr-1 animate-spin" /> : <Brain size={13} className="mr-1" />} Analyse IA
                  </Button>
                </div>
                {aiResult && (
                  <div className="text-[11px] text-foreground/90 leading-snug border border-primary/30 bg-primary/5 rounded-sm p-2 whitespace-pre-wrap" data-testid="trk-ai-result">
                    {aiResult}
                  </div>
                )}
              </div>
            )}

            <div className="p-2 space-y-1" data-testid="trk-list">
              {tracks.length === 0 ? (
                <div className="text-[11px] text-muted-foreground text-center py-10 px-3 leading-snug" data-testid="trk-list-empty">
                  Aucune piste. Les cibles apparaîtront ici en temps réel dès qu'un capteur réel (ADS-B, AIS, TMSI, SIGINT, Rogue BTS, KrakenSDR) fournit une position.
                </div>
              ) : tracks.map((t) => {
                const Ic = KIND[t.kind]?.icon || Crosshair;
                const col = trackColor(t, colorMode);
                return (
                  <button key={t.id} data-testid={`trk-row-${t.id}`}
                    onClick={() => setSelectedId(t.id)}
                    className={`w-full text-left flex items-start gap-2 border rounded-sm px-2 py-1.5 transition-colors ${t.id === selectedId ? "border-primary bg-primary/10" : "border-border hover:bg-white/5"}`}>
                    <Ic size={15} style={{ color: col }} className="mt-0.5 shrink-0" />
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span className="text-[12px] font-medium truncate">{t.label}</span>
                        {t.locked && <Lock size={11} className="text-signal-alert shrink-0" />}
                        {t.predicted_intrusion && (
                          <span data-testid={`trk-row-intrusion-${t.id}`} className="text-[8px] mono px-1 rounded-sm bg-signal-alert/20 text-signal-alert shrink-0">INTRUSION</span>
                        )}
                        <span className="text-[9px] mono ml-auto shrink-0" style={{ color: SEV_COLOR[t.severity] }}>{SEV_LABEL[t.severity]}</span>
                      </div>
                      <div className="text-[9px] mono text-muted-foreground flex items-center gap-2">
                        <span>{SOURCE[t.source] || t.source}</span>
                        {t.speed_kmh > 0 && <span>{t.speed_kmh} km/h</span>}
                        {t.heading != null && <span>{t.heading}°</span>}
                        {t.group_id && <span className="text-blue-400">fusion #{t.group_id}</span>}
                        <span className="ml-auto">{t.age_s}s</span>
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
          </ScrollArea>
        ) : (
          <ScrollArea className="flex-1">
            <div className="p-3 space-y-3">
              {/* zone builder */}
              <div className="border border-border rounded-sm p-3 space-y-2" data-testid="trk-zone-builder">
                <div className="text-[10px] uppercase tracking-widest mono text-muted-foreground">Nouvelle zone d'alerte</div>
                <Input data-testid="zone-name-input" placeholder="Nom de la zone" value={zoneName}
                  onChange={(e) => setZoneName(e.target.value)} className="h-8 text-xs" />
                <div className="flex items-center gap-2">
                  <label className="text-[10px] mono text-muted-foreground w-14">Rayon m</label>
                  <Input data-testid="zone-radius-input" type="number" value={zoneRadius}
                    onChange={(e) => setZoneRadius(e.target.value)} className="h-8 text-xs" />
                </div>
                <div className="flex items-center gap-1.5">
                  <span className="text-[10px] mono text-muted-foreground w-14">Alerte</span>
                  {["enter", "exit", "both"].map((a) => (
                    <button key={a} data-testid={`zone-alert-${a}`} onClick={() => setZoneAlertOn(a)}
                      className={`text-[10px] mono px-2 py-0.5 rounded-sm border ${zoneAlertOn === a ? "border-primary text-primary" : "border-border text-muted-foreground"}`}>
                      {a === "enter" ? "Entrée" : a === "exit" ? "Sortie" : "Les deux"}
                    </button>
                  ))}
                </div>
                <div className="flex items-center gap-1.5">
                  <Button size="sm" variant={placing ? "default" : "secondary"} data-testid="zone-place-btn"
                    onClick={() => setPlacing((p) => !p)} className="h-7 text-[11px] flex-1">
                    <MapPinLine size={13} className="mr-1" /> {placing ? "Cliquez la carte…" : pendingCenter ? "Recentrer" : "Placer le centre"}
                  </Button>
                  <Button size="sm" data-testid="zone-create-btn" onClick={createZone}
                    disabled={addZoneMut.isPending || !pendingCenter} className="h-7 text-[11px] flex-1">
                    <Plus size={13} className="mr-1" /> Créer
                  </Button>
                </div>
                {pendingCenter && (
                  <div className="text-[10px] mono text-primary">Centre : {pendingCenter.lat.toFixed(5)}, {pendingCenter.lng.toFixed(5)}</div>
                )}
              </div>

              {/* zone list */}
              <div className="space-y-1" data-testid="trk-zone-list">
                {zones.length === 0 ? (
                  <div className="text-[11px] text-muted-foreground text-center py-6">Aucune zone définie.</div>
                ) : zones.map((z) => (
                  <div key={z.id} className="flex items-center gap-2 border border-border rounded-sm px-2 py-1.5" data-testid={`zone-item-${z.id}`}>
                    <Path size={14} style={{ color: z.color || "#F59E0B" }} className="shrink-0" />
                    <div className="min-w-0 flex-1">
                      <div className="text-[12px] truncate">{z.name}</div>
                      <div className="text-[9px] mono text-muted-foreground">
                        {z.type === "circle" ? `cercle · ${Math.round(z.radius_m)} m` : `polygone · ${z.points?.length} pts`} · alerte {z.alert_on}
                      </div>
                    </div>
                    <button data-testid={`zone-del-${z.id}`} onClick={() => delZoneMut.mutate(z.id)}
                      className="text-muted-foreground hover:text-signal-alert shrink-0"><Trash size={13} /></button>
                  </div>
                ))}
              </div>

              {/* zone events */}
              <div>
                <div className="text-[10px] uppercase tracking-widest mono text-muted-foreground mb-1">Événements de zone</div>
                <div className="space-y-1" data-testid="trk-zone-events">
                  {events.length === 0 ? (
                    <div className="text-[11px] text-muted-foreground text-center py-4">Aucun franchissement de zone.</div>
                  ) : events.map((e, i) => (
                    <div key={i} className="flex items-start gap-2 border rounded-sm px-2 py-1.5"
                      style={{ borderColor: (SEV_COLOR[e.severity] || "#71717A") + "55", background: (SEV_COLOR[e.severity] || "#71717A") + "0d" }}>
                      <Target size={13} style={{ color: SEV_COLOR[e.severity] || "#71717A" }} className="mt-0.5 shrink-0" />
                      <div className="min-w-0 flex-1">
                        <div className="text-[11px] text-foreground/90 leading-snug break-words">{e.message}</div>
                        <div className="text-[9px] mono text-muted-foreground">{fmtT(e.ts)}</div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </ScrollArea>
        )}
      </div>
    </div>
  );
}

function Field({ label, value }) {
  return (
    <div className="flex flex-col">
      <span className="text-muted-foreground uppercase tracking-wide text-[9px]">{label}</span>
      <span className="text-foreground truncate">{value}</span>
    </div>
  );
}
