import React, { useState, useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useSession } from "@/context/SessionContext";
import { EmptyState } from "@/components/common";
import { MapView } from "@/components/MapView";
import { operatorColor, threatColor, THREAT_META, SEVERITY_COLOR, fmtDate } from "@/lib/format";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { WarningOctagon, ShieldWarning, CheckCircle, XCircle, CaretDown, Flag, LinkSimple } from "@phosphor-icons/react";

const LEVEL_ORDER = ["critique", "eleve", "moyen", "faible", "aucun"];

function LevelChip({ level, count }) {
  const m = THREAT_META[level];
  return (
    <div className="flex flex-col px-2.5 py-1 rounded-sm border border-border bg-surface-elevated min-w-[74px]"
      data-testid={`threat-count-${level}`}>
      <span className="text-[9px] uppercase tracking-wider text-muted-foreground">{m.label}</span>
      <span className="text-lg font-semibold mono" style={{ color: m.color }}>{count}</span>
    </div>
  );
}

function ThreatCard({ t, open, onToggle }) {
  const m = THREAT_META[t.level];
  return (
    <Collapsible open={open} onOpenChange={onToggle}
      className="rounded-sm border border-border bg-surface-elevated" style={{ borderLeft: `3px solid ${m.color}` }}>
      <CollapsibleTrigger asChild>
        <button data-testid={`threat-item-${t.cell_key}`} className="w-full text-left px-3 py-2 hover:bg-white/5">
          <div className="flex items-center gap-2">
            {t.level === "critique" ? <WarningOctagon size={15} className="text-signal-alert" />
              : t.level === "aucun" ? <CheckCircle size={15} className="text-signal-trusted" />
              : <ShieldWarning size={15} style={{ color: m.color }} />}
            <span className="w-2 h-2 rounded-full" style={{ background: operatorColor(t.operator) }} />
            <span className="text-xs font-medium">{t.operator}</span>
            <span className="ml-auto text-[10px] mono font-semibold px-1.5 py-0.5 rounded-sm"
              style={{ color: m.color, background: `${m.color}18` }}>{m.label} · {t.score}</span>
            <CaretDown size={13} className={`transition-transform text-muted-foreground ${open ? "" : "-rotate-90"}`} />
          </div>
          <div className="mono text-[10px] text-muted-foreground mt-1">
            CID {t.cell_id} · LAC {t.lac} · ARFCN {t.arfcn} · {t.max_power} dBm · {t.ciphering}
          </div>
          {/* score bar */}
          <div className="h-1 bg-background rounded-full overflow-hidden mt-1.5">
            <div className="h-full rounded-full" style={{ width: `${t.score}%`, background: m.color }} />
          </div>
        </button>
      </CollapsibleTrigger>
      <CollapsibleContent>
        <div className="px-3 pb-3 pt-1 border-t border-border/60">
          <div className="text-[10px] uppercase tracking-wider text-muted-foreground mt-2 mb-1">Indicateurs</div>
          <div className="space-y-1">
            {t.indicators.map((ind) => (
              <div key={ind.id} className="flex items-start gap-2 text-[11px]">
                {ind.triggered
                  ? <XCircle size={13} style={{ color: SEVERITY_COLOR[ind.severity] }} className="mt-0.5 shrink-0" />
                  : <CheckCircle size={13} className="text-muted-foreground/40 mt-0.5 shrink-0" />}
                <div className={ind.triggered ? "" : "opacity-40"}>
                  <span className="font-medium" style={ind.triggered ? { color: SEVERITY_COLOR[ind.severity] } : {}}>{ind.label}</span>
                  <span className="text-muted-foreground"> (+{ind.weight}) — {ind.detail}</span>
                </div>
              </div>
            ))}
          </div>
          {t.nearest && (
            <div className="mt-2 text-[10px] mono text-muted-foreground">
              Site ANFR officiel le plus proche : {t.nearest.distance_m} m · {t.nearest.system} · {t.nearest.city}
            </div>
          )}
          <div className="mt-1 text-[10px] mono text-muted-foreground">
            Observations {t.observation_count} · vue {fmtDate(t.first_seen)} → {fmtDate(t.last_seen)}
            {t.events?.length ? ` · évts: ${t.events.join(", ")}` : ""}
          </div>
          <div className="mt-2 text-[11px] p-2 rounded-sm" style={{ background: `${m.color}12`, color: m.color }}>
            {t.recommendation}
          </div>
        </div>
      </CollapsibleContent>
    </Collapsible>
  );
}

export default function Threats() {
  const { active } = useSession();
  const id = active?.id;
  const running = active?.status === "running";
  const [openKey, setOpenKey] = useState(null);

  const { data } = useQuery({
    queryKey: ["threats", id], queryFn: () => api.sessionThreats(id),
    enabled: !!id, refetchInterval: running ? 3000 : 8000,
  });
  const { data: points = [] } = useQuery({ queryKey: ["points", id], queryFn: () => api.getPoints(id), enabled: !!id });

  const threats = useMemo(() => data?.threats || [], [data]);
  const counts = data?.counts || {};
  const correlations = data?.correlations || { by_lac: [], spatial: [] };

  const flagged = useMemo(() => threats.filter((t) => t.level !== "aucun" && t.est_lat), [threats]);
  const threatFlags = flagged.map((t) => ({
    lat: t.est_lat, lon: t.est_lon, color: threatColor(t.level), crit: t.level === "critique",
    label: THREAT_META[t.level].label, score: t.score, cell_key: t.cell_key,
    operator: t.operator, cell_id: t.cell_id, arfcn: t.arfcn,
  }));
  const cellsForMap = useMemo(() => threats.filter((t) => t.est_lat).map((t) => ({ ...t, status: t.status_radio, confidence: t.confidence || 0.4 })), [threats]);
  const colorByKey = useMemo(() => Object.fromEntries(threats.map((t) => [t.cell_key, threatColor(t.level)])), [threats]);

  const critical = (counts.critique || 0) + (counts.eleve || 0);

  if (!active) return <EmptyState />;

  return (
    <div className="flex flex-col h-full">
      {/* Banner */}
      <div className={`shrink-0 flex items-center gap-3 px-4 py-2.5 border-b border-border ${critical > 0 ? "bg-signal-alert/5" : "bg-signal-trusted/5"}`}>
        {critical > 0 ? <WarningOctagon size={18} className="text-signal-alert shrink-0" /> : <ShieldWarning size={18} className="text-signal-trusted shrink-0" />}
        <div className="flex items-center gap-2" data-testid="threat-counts">
          {LEVEL_ORDER.map((l) => <LevelChip key={l} level={l} count={counts[l] || 0} />)}
        </div>
        <div className="ml-auto text-[11px] text-muted-foreground">
          {critical > 0
            ? <span className="text-signal-alert font-medium">{critical} cellule(s) à surveiller — indices d'IMSI-catcher</span>
            : "Aucune menace élevée détectée"}
        </div>
      </div>

      <div className="flex flex-1 min-h-0">
        {/* Map with flags */}
        <div className="flex-1 relative min-w-0">
          <MapView cells={cellsForMap} points={points} colorByKey={colorByKey}
            threatFlags={threatFlags} onSelect={(k) => setOpenKey(k)} />
          <div className="absolute top-3 right-3 z-[500] bg-black/70 backdrop-blur-md border border-border rounded-sm px-3 py-2 text-[10px] mono text-muted-foreground pointer-events-none space-y-0.5">
            <div className="flex items-center gap-1.5"><Flag size={11} className="text-signal-alert" /> critique / élevé</div>
            <div className="flex items-center gap-1.5"><Flag size={11} style={{ color: "#F59E0B" }} /> moyen</div>
            <div className="flex items-center gap-1.5"><Flag size={11} style={{ color: "#84CC16" }} /> faible</div>
          </div>
        </div>

        {/* Right panel */}
        <div className="w-[460px] shrink-0 border-l border-border bg-surface flex flex-col min-h-0">
          <Tabs defaultValue="threats" className="flex flex-col flex-1 min-h-0">
            <TabsList className="bg-surface-elevated rounded-none h-9 w-full justify-start border-b border-border shrink-0 px-2">
              <TabsTrigger value="threats" data-testid="tab-threats" className="text-xs rounded-sm">Menaces</TabsTrigger>
              <TabsTrigger value="correlations" data-testid="tab-correlations" className="text-xs rounded-sm">Corrélations</TabsTrigger>
            </TabsList>

            <TabsContent value="threats" className="flex-1 min-h-0 m-0">
              <ScrollArea className="h-full">
                <div className="p-2 space-y-2" data-testid="threat-list">
                  {threats.length === 0 && (
                    <div className="text-xs text-muted-foreground text-center py-10 px-4 leading-relaxed" data-testid="threat-empty">
                      Aucune cellule détectée.<br />
                      Connectez <b>S XTRIX S</b> et synchronisez, ou importez une capture réelle pour analyser les menaces.
                    </div>
                  )}
                  {threats.map((t) => (
                    <ThreatCard key={t.cell_key} t={t}
                      open={openKey === t.cell_key}
                      onToggle={(o) => setOpenKey(o ? t.cell_key : null)} />
                  ))}
                </div>
              </ScrollArea>
            </TabsContent>

            <TabsContent value="correlations" className="flex-1 min-h-0 m-0">
              <ScrollArea className="h-full">
                <div className="p-3 space-y-4" data-testid="correlations">
                  <p className="text-[11px] text-muted-foreground">{correlations.note}</p>
                  <div>
                    <div className="text-[10px] uppercase tracking-wider text-muted-foreground mb-1.5 flex items-center gap-1"><LinkSimple size={12} /> LAC partagé (même opérateur)</div>
                    {correlations.by_lac.length === 0 && <div className="text-[11px] text-muted-foreground">Aucun regroupement par LAC</div>}
                    {correlations.by_lac.map((g) => (
                      <div key={`${g.operator}-${g.lac}`} className="mono text-[11px] p-2 rounded-sm border border-border mb-1.5">
                        <span className="text-signal-active">{g.operator} · LAC {g.lac}</span>
                        <div className="text-muted-foreground mt-0.5">{g.cell_keys.length} cellules : {g.cell_keys.join(", ")}</div>
                      </div>
                    ))}
                  </div>
                  <div>
                    <div className="text-[10px] uppercase tracking-wider text-muted-foreground mb-1.5 flex items-center gap-1"><LinkSimple size={12} /> Proximité géographique (&lt; 400 m)</div>
                    {correlations.spatial.length === 0 && <div className="text-[11px] text-muted-foreground">Aucun cluster spatial</div>}
                    {correlations.spatial.map((g) => (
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
