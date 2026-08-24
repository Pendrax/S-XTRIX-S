import React, { useState, useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useSession } from "@/context/SessionContext";
import { EmptyState } from "@/components/common";
import { MapView } from "@/components/MapView";
import { operatorColor, securityColor, SECURITY_META } from "@/lib/format";
import { Switch } from "@/components/ui/switch";
import { ScrollArea } from "@/components/ui/scroll-area";
import { ShieldWarning, ShieldCheck, WarningOctagon, Buildings } from "@phosphor-icons/react";

function StatChip({ label, value, color }) {
  return (
    <div className="flex flex-col px-2.5 py-1 rounded-sm border border-border bg-surface-elevated min-w-[70px]">
      <span className="text-[9px] uppercase tracking-wider text-muted-foreground">{label}</span>
      <span className="text-sm font-semibold mono" style={color ? { color } : {}}>{value}</span>
    </div>
  );
}

export default function Security() {
  const { active } = useSession();
  const id = active?.id;
  const running = active?.status === "running";
  const [showAnfr, setShowAnfr] = useState(true);

  const { data: security } = useQuery({
    queryKey: ["security", id], queryFn: () => api.sessionSecurity(id),
    enabled: !!id, refetchInterval: running ? 3000 : 8000,
  });
  const { data: stats } = useQuery({ queryKey: ["anfr-stats"], queryFn: api.anfrStats, staleTime: 600000 });
  const { data: points = [] } = useQuery({ queryKey: ["points", id], queryFn: () => api.getPoints(id), enabled: !!id });

  const center = points[0] ? { lat: points[0].lat, lon: points[0].lon } : { lat: 48.8566, lon: 2.3522 };
  const { data: anfrSites = [] } = useQuery({
    queryKey: ["anfr-nearby", center.lat, center.lon],
    queryFn: () => api.anfrNearby({ lat: center.lat, lon: center.lon, radius_m: 4000, limit: 400 }),
    enabled: !!id && showAnfr,
  });

  const assessments = useMemo(() => security?.assessments || [], [security]);
  const counts = security?.counts || { trusted: 0, suspect: 0, rogue: 0, indetermine: 0 };
  const securityByKey = useMemo(() => Object.fromEntries(assessments.map((a) => [a.cell_key, a.security])), [assessments]);
  const cellsForMap = useMemo(() => assessments.filter((a) => a.est_lat).map((a) => ({ ...a, status: a.status_radio })), [assessments]);
  const alert = counts.rogue > 0 || counts.suspect > 0;

  if (!active) return <EmptyState />;

  return (
    <div className="flex flex-col h-full">
      {/* Banner */}
      <div className={`shrink-0 flex items-center gap-3 px-4 py-2.5 border-b border-border ${alert ? "bg-signal-alert/5" : "bg-signal-trusted/5"}`}>
        {alert ? <ShieldWarning size={18} className="text-signal-alert shrink-0" /> : <ShieldCheck size={18} className="text-signal-trusted shrink-0" />}
        <div className="flex items-center gap-2" data-testid="security-counts">
          <StatChip label="Fiables" value={counts.trusted} color="#10B981" />
          <StatChip label="Suspectes" value={counts.suspect} color="#F59E0B" />
          <StatChip label="Rogue" value={counts.rogue} color="#EF4444" />
          <StatChip label="Indét." value={counts.indetermine} color="#71717A" />
        </div>
        <div className="ml-auto flex items-center gap-3 text-[11px] mono text-muted-foreground">
          <Buildings size={14} className="text-signal-trusted" />
          Réf. ANFR : <span className="text-foreground/80">{stats ? stats.total.toLocaleString("fr-FR") : "…"}</span> sites France
          <label className="flex items-center gap-1.5 ml-2 cursor-pointer">
            Sites ANFR <Switch data-testid="toggle-anfr" checked={showAnfr} onCheckedChange={setShowAnfr} className="scale-90" />
          </label>
        </div>
      </div>

      <div className="flex flex-1 min-h-0">
        {/* Map */}
        <div className="flex-1 relative min-w-0">
          <MapView cells={cellsForMap} points={points} securityByKey={securityByKey}
            anfrSites={showAnfr ? anfrSites : []} />
          <div className="absolute top-3 right-3 z-[500] bg-black/70 backdrop-blur-md border border-border rounded-sm px-3 py-2 text-[10px] mono text-muted-foreground pointer-events-none space-y-0.5">
            <div className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full bg-signal-trusted" /> cellule fiable</div>
            <div className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full bg-signal-unknown" /> suspecte</div>
            <div className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full bg-signal-alert" /> rogue</div>
            <div className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full bg-signal-trusted opacity-70" /> site ANFR officiel</div>
          </div>
        </div>

        {/* Assessments table */}
        <div className="w-[440px] shrink-0 border-l border-border bg-surface flex flex-col min-h-0">
          <div className="px-3 py-2 border-b border-border text-xs font-semibold uppercase tracking-wide text-muted-foreground shrink-0">
            Évaluation sécurité BTS temps réel
          </div>
          <ScrollArea className="flex-1">
            <div className="p-2 space-y-2" data-testid="security-list">
              {assessments.length === 0 && <div className="text-xs text-muted-foreground text-center py-8">Aucune cellule évaluée</div>}
              {assessments.map((a) => {
                const meta = SECURITY_META[a.security] || SECURITY_META.indetermine;
                return (
                  <div key={a.cell_key} data-testid={`security-item-${a.cell_key}`}
                    className="rounded-sm border border-border bg-surface-elevated p-2.5"
                    style={{ borderLeft: `3px solid ${meta.color}` }}>
                    <div className="flex items-center gap-2">
                      {a.security === "rogue" ? <WarningOctagon size={14} className="text-signal-alert" />
                        : a.security === "trusted" ? <ShieldCheck size={14} className="text-signal-trusted" />
                        : <ShieldWarning size={14} style={{ color: meta.color }} />}
                      <span className="w-2 h-2 rounded-full" style={{ background: operatorColor(a.operator) }} />
                      <span className="text-xs font-medium">{a.operator}</span>
                      <span className="ml-auto text-[10px] mono font-semibold px-1.5 py-0.5 rounded-sm"
                        style={{ color: meta.color, background: `${meta.color}18` }}>{meta.label}{a.score != null ? ` · ${a.score}` : ""}</span>
                    </div>
                    <div className="mono text-[10px] text-muted-foreground mt-1">CID {a.cell_id} · LAC {a.lac} · ARFCN {a.arfcn} · {a.max_power} dBm</div>
                    {a.nearest && (
                      <div className="mono text-[10px] text-foreground/60 mt-0.5">
                        Site officiel : {a.nearest.distance_m} m · {a.nearest.system} · {a.nearest.city}
                      </div>
                    )}
                    <ul className="mt-1 space-y-0.5">
                      {a.reasons.map((r) => (
                        <li key={`${a.cell_key}-${r}`} className="text-[10px] text-muted-foreground flex gap-1.5">
                          <span style={{ color: meta.color }}>›</span>{r}
                        </li>
                      ))}
                    </ul>
                  </div>
                );
              })}
            </div>
          </ScrollArea>
        </div>
      </div>
    </div>
  );
}
