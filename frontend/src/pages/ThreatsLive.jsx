import React, { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { MapContainer, TileLayer, CircleMarker, Circle, Popup, useMap } from "react-leaflet";
import { api } from "@/lib/api";
import { ScrollArea } from "@/components/ui/scroll-area";
import {
  Siren, WarningOctagon, ShieldWarning, IdentificationCard, Crosshair, Broadcast,
  MapPinLine, WarningCircle,
} from "@phosphor-icons/react";

const SEV_COLOR = { critical: "#EF4444", high: "#F97316", warning: "#F59E0B", info: "#22D3EE" };
const SEV_LABEL = { critical: "CRITIQUE", high: "ÉLEVÉ", warning: "MODÉRÉ", info: "INFO" };
const SOURCE = {
  rogue_bts: { label: "Rogue BTS", icon: WarningOctagon },
  bts_guardian: { label: "Clone BTS", icon: ShieldWarning },
  tscm: { label: "Scanner hostile", icon: ShieldWarning },
  tmsi_target: { label: "Cible TMSI", icon: IdentificationCard },
  sigint: { label: "SIGINT", icon: Crosshair },
  station: { label: "Station 24/7", icon: Broadcast },
};
const fmtT = (ts) => (ts ? new Date(ts * 1000).toLocaleTimeString() : "—");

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

function StatTile({ label, value, color, testid }) {
  return (
    <div className="border border-border rounded-sm px-3 py-1.5 bg-surface flex items-center justify-between" data-testid={testid}>
      <span className="text-[10px] uppercase tracking-wider text-muted-foreground">{label}</span>
      <span className="mono text-lg font-bold" style={{ color: value ? color : undefined }}>{value}</span>
    </div>
  );
}

export default function ThreatsLive() {
  const { data } = useQuery({ queryKey: ["threats-live"], queryFn: api.threatsLive, refetchInterval: 4000 });
  const stats = data?.stats || { by_severity: {}, by_source: {}, total: 0, on_map: 0 };
  const points = data?.map_points || [];
  const feed = data?.feed || [];
  const bySev = stats.by_severity || {};
  const bySrc = stats.by_source || {};
  const center = points[0] ? [points[0].lat, points[0].lon] : [48.8566, 2.3522];
  const critical = (bySev.critical || 0) + (bySev.high || 0);

  return (
    <div className="flex h-full min-h-0" data-testid="threats-live-page">
      {/* ---- Map column ---- */}
      <div className="flex-1 flex flex-col min-w-0">
        <div className="px-4 py-2.5 border-b border-border flex items-center gap-3 flex-wrap">
          <Siren size={16} weight={critical ? "fill" : "regular"}
            className={critical ? "text-signal-alert" : "text-primary"} />
          <span className="text-sm font-semibold">Menaces temps réel</span>
          <span data-testid="tl-live-badge"
            className="text-[10px] mono px-1.5 py-0.5 rounded-sm border border-signal-active/40 text-signal-active flex items-center gap-1">
            <span className="w-1.5 h-1.5 rounded-full bg-signal-active animate-pulse" /> LIVE
          </span>
          {critical > 0 && (
            <span data-testid="tl-alarm"
              className="text-[10px] mono px-1.5 py-0.5 rounded-sm border border-signal-alert/50 text-signal-alert bg-signal-alert/10 flex items-center gap-1">
              <WarningOctagon size={11} weight="fill" /> {critical} menace(s) prioritaire(s)
            </span>
          )}
          <span className="ml-auto text-[11px] mono text-muted-foreground" data-testid="tl-total">
            {stats.total} menace(s) · {stats.on_map} sur carte
          </span>
        </div>

        {/* severity strip */}
        <div className="px-4 py-2 border-b border-border grid grid-cols-4 gap-2" data-testid="tl-stats">
          <StatTile testid="tl-stat-critical" label="Critiques" value={bySev.critical || 0} color={SEV_COLOR.critical} />
          <StatTile testid="tl-stat-high" label="Élevées" value={bySev.high || 0} color={SEV_COLOR.high} />
          <StatTile testid="tl-stat-warning" label="Modérées" value={bySev.warning || 0} color={SEV_COLOR.warning} />
          <StatTile testid="tl-stat-info" label="Info" value={bySev.info || 0} color={SEV_COLOR.info} />
        </div>

        <div className="flex-1 min-h-0 relative">
          <MapContainer center={center} zoom={13} minZoom={3} maxZoom={19}
            className="h-full w-full" zoomControl={true} data-testid="tl-map">
            <TileLayer url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
              attribution="&copy; OpenStreetMap" className="dark-tiles"
              maxZoom={19} maxNativeZoom={19} keepBuffer={4} />
            <AutoSize />
            {points.map((p) => (
              <React.Fragment key={p.id}>
                {p.severity === "critical" && (
                  <Circle center={[p.lat, p.lon]} radius={150}
                    pathOptions={{ color: p.color, fillColor: p.color, fillOpacity: 0.06, weight: 1 }} />
                )}
                <CircleMarker center={[p.lat, p.lon]}
                  radius={p.severity === "critical" ? 9 : p.severity === "high" ? 7 : 6}
                  pathOptions={{ color: p.color, fillColor: p.color, fillOpacity: 0.7, weight: 2 }}>
                  <Popup>
                    <div className="mono text-xs">
                      <b style={{ color: p.color }}>{SOURCE[p.source]?.label || p.source} · {SEV_LABEL[p.severity]}</b><br />
                      {p.label}<br />
                      <span style={{ opacity: 0.8 }}>{p.detail}</span>
                      {p.score != null ? <><br />score {p.score}</> : null}
                    </div>
                  </Popup>
                </CircleMarker>
              </React.Fragment>
            ))}
          </MapContainer>
          {points.length === 0 && (
            <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
              <div className="text-center text-muted-foreground bg-surface/85 border border-border rounded-sm px-4 py-3"
                data-testid="tl-map-empty">
                <MapPinLine size={26} className="mx-auto mb-2 opacity-50" />
                <p className="text-xs">Aucune menace géolocalisée pour l'instant</p>
                <p className="text-[10px] mt-0.5">Les scanners TSCM (domaine fréquentiel, sans position) restent listés dans le flux →</p>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* ---- Alert feed column ---- */}
      <div className="w-96 shrink-0 border-l border-border flex flex-col" data-testid="tl-feed-panel">
        <div className="px-4 h-11 shrink-0 flex items-center gap-2 border-b border-border">
          <WarningCircle size={14} className="text-signal-warning" />
          <span className="text-[10px] uppercase tracking-widest mono text-muted-foreground">Flux d'alertes 24/7</span>
          <span className="ml-auto flex gap-1" data-testid="tl-source-chips">
            {Object.entries(bySrc).map(([s, n]) => {
              const M = SOURCE[s];
              const Ic = M?.icon;
              return (
                <span key={s} title={M?.label || s}
                  className="text-[9px] mono px-1 py-0.5 rounded-sm border border-border text-muted-foreground flex items-center gap-1">
                  {Ic && <Ic size={10} />}{n}
                </span>
              );
            })}
          </span>
        </div>
        <ScrollArea className="flex-1">
          <div className="p-2 space-y-1" data-testid="tl-feed">
            {feed.length === 0 ? (
              <div className="text-[11px] text-muted-foreground text-center py-12 px-3 leading-snug" data-testid="tl-feed-empty">
                Aucune alerte. Les détections <span className="text-foreground">Rogue BTS</span>, <span className="text-foreground">scanners TSCM</span>,
                {" "}<span className="text-foreground">cibles TMSI re-paginées</span> et <span className="text-foreground">SIGINT</span> apparaîtront ici en temps réel.
              </div>
            ) : feed.map((f, i) => {
              const M = SOURCE[f.source];
              const Ic = M?.icon || WarningCircle;
              const col = f.color || "#71717A";
              return (
                <div key={`${f.source}-${f.ts}-${i}`} data-testid="tl-feed-item"
                  className="flex items-start gap-2 border rounded-sm px-2 py-1.5"
                  style={{ borderColor: col + "55", background: col + "0d" }}>
                  <Ic size={14} style={{ color: col }} className="mt-0.5 shrink-0" />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className="text-[9px] mono uppercase tracking-wide" style={{ color: col }}>{SEV_LABEL[f.severity] || f.severity}</span>
                      <span className="text-[9px] mono text-muted-foreground">{M?.label || f.source}</span>
                      <span className="text-[9px] mono text-muted-foreground ml-auto shrink-0">{fmtT(f.ts)}</span>
                    </div>
                    <div className="text-[11px] text-foreground/90 break-words leading-snug">{f.message}</div>
                  </div>
                </div>
              );
            })}
          </div>
        </ScrollArea>
      </div>
    </div>
  );
}
