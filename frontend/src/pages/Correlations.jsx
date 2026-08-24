import React, { useState, useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { MapView } from "@/components/MapView";
import { operatorColor, threatColor, THREAT_META, fmtDate } from "@/lib/format";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs";
import { ClockCounterClockwise, Path, LinkSimple, WarningOctagon, ShieldWarning, MapPin, Fire } from "@phosphor-icons/react";

const LEVEL_ORDER = ["critique", "eleve", "moyen", "faible", "aucun"];

function LevelChip({ level, count }) {
  const m = THREAT_META[level];
  return (
    <div className="flex flex-col px-2.5 py-1 rounded-sm border border-border bg-surface-elevated min-w-[74px]"
      data-testid={`corr-count-${level}`}>
      <span className="text-[9px] uppercase tracking-wider text-muted-foreground">{m.label}</span>
      <span className="text-lg font-semibold mono" style={{ color: m.color }}>{count}</span>
    </div>
  );
}

function daysBetween(a, b) {
  try {
    const d = (new Date(b) - new Date(a)) / 86400000;
    return d >= 1 ? `${Math.round(d)} j` : `${Math.max(1, Math.round(d * 24))} h`;
  } catch { return "—"; }
}

function ThreatRow({ t, extra, onSelect }) {
  const m = THREAT_META[t.level];
  return (
    <button data-testid={`corr-item-${t.cell_key}`} onClick={() => onSelect?.(t)}
      className="w-full text-left rounded-sm border border-border bg-surface-elevated px-3 py-2 hover:bg-white/5 transition-colors"
      style={{ borderLeft: `3px solid ${m.color}` }}>
      <div className="flex items-center gap-2">
        <span className="w-2 h-2 rounded-full" style={{ background: operatorColor(t.operator) }} />
        <span className="text-xs font-medium">{t.operator}</span>
        <span className="ml-auto text-[10px] mono font-semibold px-1.5 py-0.5 rounded-sm"
          style={{ color: m.color, background: `${m.color}18` }}>{m.label} · {t.score}</span>
      </div>
      <div className="mono text-[10px] text-muted-foreground mt-1">
        CID {t.cell_id} · LAC {t.lac} · ARFCN {t.arfcn} · {t.band || "—"}
      </div>
      <div className="mono text-[10px] text-muted-foreground mt-0.5">{extra}</div>
    </button>
  );
}

export default function Correlations() {
  const [center, setCenter] = useState(null);
  const [showHeat, setShowHeat] = useState(true);

  const { data } = useQuery({
    queryKey: ["campaign-correlation"], queryFn: api.campaignCorrelation, refetchInterval: 8000,
  });

  const threats = useMemo(() => data?.threats || [], [data]);
  const counts = data?.counts || {};
  const corr = data?.correlations || { persistent: [], mobile: [], by_lac: [], spatial: [] };
  const sessionsTotal = data?.sessions_total || 0;

  const flagged = useMemo(() => threats.filter((t) => t.level !== "aucun" && t.est_lat), [threats]);
  const threatFlags = flagged.map((t) => ({
    lat: t.est_lat, lon: t.est_lon, color: threatColor(t.level), crit: t.level === "critique",
    label: THREAT_META[t.level].label, score: t.score, cell_key: t.cell_key,
    operator: t.operator, cell_id: t.cell_id, arfcn: t.arfcn,
  }));
  const cellsForMap = useMemo(() => threats.filter((t) => t.est_lat).map((t) => ({ ...t, status: t.status_radio, confidence: t.confidence || 0.4 })), [threats]);
  const colorByKey = useMemo(() => Object.fromEntries(threats.map((t) => [t.cell_key, threatColor(t.level)])), [threats]);
  const keyToThreat = useMemo(() => Object.fromEntries(threats.map((t) => [t.cell_key, t])), [threats]);

  // Heatmap of IMSI-catcher detections over time (all sessions): every observed
  // position of every flagged cell, weighted by threat score + detection density.
  const heatPoints = useMemo(() => {
    const pts = [];
    threats.filter((t) => t.level !== "aucun").forEach((t) => {
      const w = Math.max(0.18, (t.score || 0) / 100);
      const positions = (t.positions && t.positions.length)
        ? t.positions
        : (t.est_lat != null ? [{ lat: t.est_lat, lon: t.est_lon, n: t.observation_count || 1 }] : []);
      positions.forEach((p) => {
        if (p.lat == null || p.lon == null) return;
        const intensity = Math.min(1, w * (1 + Math.log2(1 + (p.n || 1)) * 0.18));
        pts.push([p.lat, p.lon, intensity]);
      });
    });
    return pts;
  }, [threats]);

  const critical = (counts.critique || 0) + (counts.eleve || 0);
  const onSelect = (t) => { if (t?.est_lat) setCenter([t.est_lat, t.est_lon]); };

  return (
    <div className="flex flex-col h-full">
      {/* Banner */}
      <div className={`shrink-0 flex items-center gap-3 px-4 py-2.5 border-b border-border ${critical > 0 ? "bg-signal-alert/5" : "bg-signal-trusted/5"}`}>
        {critical > 0 ? <WarningOctagon size={18} className="text-signal-alert shrink-0" /> : <ShieldWarning size={18} className="text-signal-trusted shrink-0" />}
        <div className="flex items-center gap-2" data-testid="corr-counts">
          {LEVEL_ORDER.map((l) => <LevelChip key={l} level={l} count={counts[l] || 0} />)}
        </div>
        <div className="ml-auto text-[11px] text-muted-foreground">
          Corrélation de campagne · {sessionsTotal} session(s) · {corr.persistent?.length || 0} persistante(s) · {corr.mobile?.length || 0} mobile(s)
        </div>
      </div>

      <div className="flex flex-1 min-h-0">
        {/* Map */}
        <div className="flex-1 relative min-w-0">
          <MapView cells={cellsForMap} colorByKey={colorByKey} center={center}
            threatFlags={threatFlags} heatPoints={showHeat ? heatPoints : null}
            onSelect={(k) => onSelect(keyToThreat[k])} />
          <div className="absolute top-3 right-3 z-[500] bg-black/70 backdrop-blur-md border border-border rounded-sm px-3 py-2 space-y-2 pointer-events-auto" data-testid="heat-control">
            <div className="flex items-center gap-2">
              <Fire size={13} className={showHeat ? "text-signal-alert" : "text-muted-foreground"} />
              <span className="text-[11px] text-muted-foreground flex-1">Carte de chaleur</span>
              <Switch checked={showHeat} onCheckedChange={setShowHeat} data-testid="heat-toggle" className="scale-75 origin-right" />
            </div>
            {showHeat && (
              <div className="pt-0.5">
                <div className="h-1.5 w-40 rounded-full" style={{ background: "linear-gradient(90deg,#22d3ee,#84cc16,#f59e0b,#f97316,#ef4444)" }} />
                <div className="flex justify-between text-[9px] mono text-muted-foreground mt-0.5">
                  <span>faible</span><span>densité / menace</span><span>élevé</span>
                </div>
              </div>
            )}
            <div className="text-[9px] mono text-muted-foreground pt-0.5 border-t border-border/60">Toutes sessions · au fil du temps</div>
          </div>
        </div>

        {/* Right panel */}
        <div className="w-[480px] shrink-0 border-l border-border bg-surface flex flex-col min-h-0">
          <Tabs defaultValue="persistent" className="flex flex-col flex-1 min-h-0">
            <TabsList className="bg-surface-elevated rounded-none h-9 w-full justify-start border-b border-border shrink-0 px-2">
              <TabsTrigger value="persistent" data-testid="tab-persistent" className="text-xs rounded-sm gap-1"><ClockCounterClockwise size={13} /> Persistantes</TabsTrigger>
              <TabsTrigger value="mobile" data-testid="tab-mobile" className="text-xs rounded-sm gap-1"><Path size={13} /> Mobiles</TabsTrigger>
              <TabsTrigger value="groups" data-testid="tab-groups" className="text-xs rounded-sm gap-1"><LinkSimple size={13} /> Groupes</TabsTrigger>
            </TabsList>

            {/* Persistence in time (multi-session) */}
            <TabsContent value="persistent" className="flex-1 min-h-0 m-0">
              <ScrollArea className="h-full">
                <div className="p-2 space-y-2" data-testid="persistent-list">
                  <p className="text-[11px] text-muted-foreground px-1 pt-1">Cellules suspectes revues dans plusieurs sessions (persistance temporelle = indice d'IMSI-catcher installé).</p>
                  {(corr.persistent || []).length === 0 && <div className="text-xs text-muted-foreground text-center py-8">Aucune menace persistante inter-sessions.</div>}
                  {(corr.persistent || []).map((t) => (
                    <ThreatRow key={t.cell_key} t={t} onSelect={onSelect}
                      extra={`${t.sessions} sessions · ${t.observation_count} obs · ${fmtDate(t.first_seen)} → ${fmtDate(t.last_seen)} (${daysBetween(t.first_seen, t.last_seen)})`} />
                  ))}
                </div>
              </ScrollArea>
            </TabsContent>

            {/* Mobile IMSI-catcher (spatial spread) */}
            <TabsContent value="mobile" className="flex-1 min-h-0 m-0">
              <ScrollArea className="h-full">
                <div className="p-2 space-y-2" data-testid="mobile-list">
                  <p className="text-[11px] text-muted-foreground px-1 pt-1">Même cellule observée à des positions éloignées (&gt; 500 m) — antenne potentiellement mobile.</p>
                  {(corr.mobile || []).length === 0 && <div className="text-xs text-muted-foreground text-center py-8">Aucun IMSI-catcher mobile détecté.</div>}
                  {(corr.mobile || []).map((t) => (
                    <ThreatRow key={t.cell_key} t={t} onSelect={onSelect}
                      extra={`déplacement ${t.position_spread_m} m · ${(t.positions || []).length} positions`} />
                  ))}
                </div>
              </ScrollArea>
            </TabsContent>

            {/* Groups: LAC + spatial */}
            <TabsContent value="groups" className="flex-1 min-h-0 m-0">
              <ScrollArea className="h-full">
                <div className="p-3 space-y-4" data-testid="groups-list">
                  <div>
                    <div className="text-[10px] uppercase tracking-wider text-muted-foreground mb-1.5 flex items-center gap-1"><LinkSimple size={12} /> LAC partagé (même opérateur)</div>
                    {(corr.by_lac || []).length === 0 && <div className="text-[11px] text-muted-foreground">Aucun regroupement par LAC</div>}
                    {(corr.by_lac || []).map((g) => (
                      <div key={`${g.operator}-${g.lac}`} className="mono text-[11px] p-2 rounded-sm border border-border mb-1.5">
                        <span className="text-signal-active">{g.operator} · LAC {g.lac}</span>
                        <div className="text-muted-foreground mt-0.5">{g.cell_keys.length} cellules : {g.cell_keys.join(", ")}</div>
                      </div>
                    ))}
                  </div>
                  <div>
                    <div className="text-[10px] uppercase tracking-wider text-muted-foreground mb-1.5 flex items-center gap-1"><MapPin size={12} /> Proximité géographique (&lt; 400 m)</div>
                    {(corr.spatial || []).length === 0 && <div className="text-[11px] text-muted-foreground">Aucun cluster spatial</div>}
                    {(corr.spatial || []).map((g) => (
                      <div key={g.cell_keys.join(",")} className="mono text-[11px] p-2 rounded-sm border border-border mb-1.5 text-muted-foreground">
                        {g.cell_keys.length} cellules groupées : {g.cell_keys.join(", ")}
                      </div>
                    ))}
                  </div>
                </div>
              </ScrollArea>
            </TabsContent>
          </Tabs>
        </div>
      </div>
    </div>
  );
}
