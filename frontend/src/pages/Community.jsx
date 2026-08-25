import React, { useState, useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { MapView } from "@/components/MapView";
import { operatorColor, reliabilityColor, reliabilityLabel, fmtDate, fmtDbm } from "@/lib/format";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Globe, MagnifyingGlass, Stack, MapPin, UsersThree } from "@phosphor-icons/react";

function StatChip({ label, value, color }) {
  return (
    <div className="flex flex-col px-2.5 py-1 rounded-sm border border-border bg-surface-elevated min-w-[80px]">
      <span className="text-[9px] uppercase tracking-wider text-muted-foreground">{label}</span>
      <span className="text-sm font-semibold mono" style={color ? { color } : {}}>{value}</span>
    </div>
  );
}

export default function Community() {
  const [operator, setOperator] = useState("all");
  const [q, setQ] = useState("");

  const { data } = useQuery({ queryKey: ["community-map"], queryFn: api.communityMap, refetchInterval: 8000 });

  const allCells = useMemo(() => data?.cells || [], [data]);
  const byOperator = data?.by_operator || [];

  const filtered = useMemo(() => {
    const term = q.trim().toLowerCase();
    return allCells.filter((c) => {
      if (operator !== "all" && c.operator !== operator) return false;
      if (!term) return true;
      return `${c.cell_id} ${c.lac} ${c.arfcn} ${c.operator} ${c.cell_key}`.toLowerCase().includes(term);
    });
  }, [allCells, operator, q]);

  const cellsForMap = useMemo(
    () => filtered.filter((c) => c.lat != null).map((c) => ({
      ...c, est_lat: c.lat, est_lon: c.lon, status: "active",
      confidence: Math.max(0.15, (c.reliability || 0) / 100),
    })), [filtered]);
  const colorByKey = useMemo(
    () => Object.fromEntries(filtered.map((c) => [c.cell_key, reliabilityColor(c.reliability)])), [filtered]);

  const operators = ["all", ...byOperator.map((o) => o.operator).filter((o) => o && o !== "—")];

  return (
    <div className="flex flex-col h-full">
      {/* Banner */}
      <div className="shrink-0 flex items-center gap-3 px-4 py-2.5 border-b border-border bg-surface">
        <Globe size={18} className="text-signal-active shrink-0" />
        <div className="flex items-center gap-2" data-testid="community-stats">
          <StatChip label="Cellules" value={data?.total_cells ?? "…"} color="#22d3ee" />
          <StatChip label="Sessions" value={data?.sessions_total ?? "…"} />
          <StatChip label="Géolocalisées" value={data?.positioned ?? "…"} color="#10B981" />
        </div>
        <div className="ml-auto flex items-center gap-3 text-[11px] mono text-muted-foreground">
          <UsersThree size={14} className="text-signal-active" />
          Base crowdsourcée · fusion multi-sessions par cell_key
        </div>
      </div>

      <div className="flex flex-1 min-h-0">
        {/* Map */}
        <div className="flex-1 relative min-w-0">
          <MapView cells={cellsForMap} colorByKey={colorByKey} />
          <div className="absolute top-3 right-3 z-[500] bg-black/70 backdrop-blur-md border border-border rounded-sm px-3 py-2 text-[10px] mono text-muted-foreground pointer-events-none space-y-0.5">
            <div className="text-foreground/80 mb-0.5">Fiabilité (taille + couleur)</div>
            <div className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full" style={{ background: "#10B981" }} /> élevée (≥75)</div>
            <div className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full" style={{ background: "#F59E0B" }} /> moyenne (≥45)</div>
            <div className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full" style={{ background: "#EF4444" }} /> faible</div>
            {cellsForMap.length === 0 && (
              <div className="text-signal-unknown max-w-[180px] leading-relaxed pt-1 border-t border-border/60 mt-1">Aucune cellule géolocalisée pour l'instant (scans sans GPS). Elles apparaissent dans la liste →</div>
            )}
          </div>
        </div>

        {/* Right panel */}
        <div className="w-[440px] shrink-0 border-l border-border bg-surface flex flex-col min-h-0">
          <div className="p-3 space-y-2.5 border-b border-border shrink-0">
            <div className="relative">
              <MagnifyingGlass size={14} className="absolute left-2 top-2.5 text-muted-foreground" />
              <Input data-testid="community-search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="CID, LAC, ARFCN, opérateur…"
                className="h-8 pl-7 bg-surface-elevated border-border rounded-sm text-xs" />
            </div>
            <Select value={operator} onValueChange={setOperator}>
              <SelectTrigger data-testid="community-operator" className="h-8 bg-surface-elevated border-border rounded-sm text-xs"><SelectValue /></SelectTrigger>
              <SelectContent className="bg-surface-elevated border-border">
                {operators.map((o) => <SelectItem key={o} value={o}>{o === "all" ? "Tous opérateurs" : o}</SelectItem>)}
              </SelectContent>
            </Select>
          </div>

          <ScrollArea className="flex-1">
            <div className="p-2 space-y-2" data-testid="community-list">
              {filtered.length === 0 && <div className="text-xs text-muted-foreground text-center py-10">Aucune cellule dans la base.</div>}
              {filtered.map((c) => {
                const col = reliabilityColor(c.reliability);
                return (
                  <div key={c.cell_key} data-testid={`community-item-${c.cell_key}`}
                    className="rounded-sm border border-border bg-surface-elevated p-2.5"
                    style={{ borderLeft: `3px solid ${col}` }}>
                    <div className="flex items-center gap-2">
                      <span className="w-2 h-2 rounded-full" style={{ background: operatorColor(c.operator) }} />
                      <span className="text-xs font-medium">{c.operator || "?"}</span>
                      {c.lat != null && <MapPin size={12} className="text-signal-trusted" />}
                      <span className="ml-auto text-[10px] mono font-semibold px-1.5 py-0.5 rounded-sm"
                        style={{ color: col, background: `${col}18` }}>{reliabilityLabel(c.reliability)} · {c.reliability}</span>
                    </div>
                    <div className="h-1 bg-background rounded-full overflow-hidden mt-1.5">
                      <div className="h-full rounded-full" style={{ width: `${c.reliability}%`, background: col }} />
                    </div>
                    <div className="mono text-[10px] text-muted-foreground mt-1.5">CID {c.cell_id} · LAC {c.lac} · A{c.arfcn} · {c.band || "—"} · {fmtDbm(c.max_power)}</div>
                    <div className="mono text-[10px] text-foreground/60 mt-0.5 flex items-center gap-3">
                      <span className="flex items-center gap-1"><Stack size={11} /> {c.sessions} session(s)</span>
                      <span>{c.observation_count} obs</span>
                      <span>{c.positions} position(s)</span>
                    </div>
                    <div className="mono text-[9px] text-muted-foreground mt-0.5">vue {fmtDate(c.first_seen)} → {fmtDate(c.last_seen)}</div>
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
