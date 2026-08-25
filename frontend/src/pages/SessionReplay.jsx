import React, { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useSession } from "@/context/SessionContext";
import { EmptyState } from "@/components/common";
import { CellDetailPanel } from "@/components/CellDetailPanel";
import { operatorColor, confidenceColor, powerColor, EVENT_META, fmtDate, fmtTime, fmtBytes, fmtDbm } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { ScrollArea } from "@/components/ui/scroll-area";
import { FileArrowDown, DownloadSimple, GitDiff } from "@phosphor-icons/react";
import { toast } from "sonner";

export default function SessionReplay() {
  const { active, sessions } = useSession();
  const id = active?.id;
  const qc = useQueryClient();
  const [evType, setEvType] = useState("all");
  const [evSev, setEvSev] = useState("all");
  const [selected, setSelected] = useState(null);
  const [panelOpen, setPanelOpen] = useState(false);
  const [compareB, setCompareB] = useState("");

  const { data: cells = [] } = useQuery({ queryKey: ["cells", id], queryFn: () => api.cells({ session_id: id }), enabled: !!id, refetchInterval: 5000 });
  const evParams = { session_id: id, limit: 300 };
  if (evType !== "all") evParams.type = evType;
  if (evSev !== "all") evParams.severity = evSev;
  const { data: events = [] } = useQuery({ queryKey: ["events-replay", id, evType, evSev], queryFn: () => api.events(evParams), enabled: !!id, refetchInterval: 5000 });
  const { data: artifacts = [] } = useQuery({ queryKey: ["artifacts", id], queryFn: () => api.artifacts(id), enabled: !!id, refetchInterval: 5000 });
  const { data: cmp } = useQuery({ queryKey: ["compare", id, compareB], queryFn: () => api.compare(id, compareB), enabled: !!id && !!compareB });

  const exportM = useMutation({
    mutationFn: () => api.exportPcap(id),
    onSuccess: (a) => { toast.success(`PCAP généré · ${a.packets} paquets`); qc.invalidateQueries({ queryKey: ["artifacts", id] }); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Export impossible"),
  });

  const openCell = (key) => { setSelected(key); setPanelOpen(true); };

  if (!active) return <EmptyState />;

  return (
    <div className="flex flex-col h-full p-3 gap-3">
      {/* Export bar */}
      <div className="flex items-center gap-3 flex-wrap shrink-0 border border-border bg-surface rounded-sm p-3">
        <div className="min-w-0">
          <div className="text-sm font-semibold truncate">{active.name}</div>
          <div className="text-[11px] mono text-muted-foreground">
            {fmtDate(active.created_at)} · {active.stats?.observations || 0} obs · {cells.length} cellules
          </div>
        </div>
        <Button data-testid="export-pcap-btn" size="sm" className="h-8 gap-1.5 rounded-sm ml-auto"
          onClick={() => exportM.mutate()} disabled={exportM.isPending}>
          <FileArrowDown size={15} /> {exportM.isPending ? "Génération…" : "Exporter PCAP GSMTAP"}
        </Button>
      </div>

      {artifacts.length > 0 && (
        <div className="flex items-center gap-2 flex-wrap shrink-0" data-testid="artifacts-list">
          {artifacts.map((a) => (
            <a key={a.id} href={api.downloadUrl(a.id)} data-testid={`artifact-${a.id}`}
              className="flex items-center gap-2 text-xs mono px-2.5 py-1.5 rounded-sm border border-border bg-surface hover:bg-white/5 transition-colors">
              <DownloadSimple size={14} className="text-primary" />
              {a.filename} <span className="text-muted-foreground">· {a.packets}pkt · {fmtBytes(a.size)}</span>
            </a>
          ))}
        </div>
      )}

      <Tabs defaultValue="events" className="flex-1 min-h-0 flex flex-col">
        <TabsList className="bg-surface-elevated rounded-sm h-9 w-fit shrink-0">
          <TabsTrigger value="events" data-testid="tab-events" className="text-xs rounded-sm px-4">Événements</TabsTrigger>
          <TabsTrigger value="cells" data-testid="tab-cells" className="text-xs rounded-sm px-4">Cellules</TabsTrigger>
          <TabsTrigger value="compare" data-testid="tab-compare" className="text-xs rounded-sm px-4">Comparaison</TabsTrigger>
        </TabsList>

        {/* EVENTS */}
        <TabsContent value="events" className="flex-1 min-h-0 mt-3">
          <div className="flex items-center gap-2 mb-2">
            <Select value={evType} onValueChange={setEvType}>
              <SelectTrigger data-testid="ev-type-filter" className="h-8 w-48 bg-surface-elevated border-border rounded-sm text-xs"><SelectValue /></SelectTrigger>
              <SelectContent className="bg-surface-elevated border-border">
                <SelectItem value="all">Tous types</SelectItem>
                {Object.entries(EVENT_META).map(([k, v]) => <SelectItem key={k} value={k}>{v.label}</SelectItem>)}
              </SelectContent>
            </Select>
            <Select value={evSev} onValueChange={setEvSev}>
              <SelectTrigger data-testid="ev-sev-filter" className="h-8 w-40 bg-surface-elevated border-border rounded-sm text-xs"><SelectValue /></SelectTrigger>
              <SelectContent className="bg-surface-elevated border-border">
                <SelectItem value="all">Toute sévérité</SelectItem>
                <SelectItem value="info">Info</SelectItem>
                <SelectItem value="warning">Warning</SelectItem>
                <SelectItem value="critical">Critical</SelectItem>
              </SelectContent>
            </Select>
            <span className="text-xs mono text-muted-foreground ml-auto">{events.length} événements</span>
          </div>
          <div className="border border-border rounded-sm bg-surface h-[calc(100%-2.5rem)] overflow-hidden">
            <ScrollArea className="h-full">
              <table className="w-full text-xs" data-testid="events-table">
                <thead className="sticky top-0 bg-black/60 backdrop-blur-md border-b border-border">
                  <tr className="text-left text-muted-foreground">
                    <th className="px-3 py-2 font-medium">Heure</th>
                    <th className="px-3 py-2 font-medium">Type</th>
                    <th className="px-3 py-2 font-medium">Sévérité</th>
                    <th className="px-3 py-2 font-medium">Message</th>
                    <th className="px-3 py-2 font-medium">Cell</th>
                  </tr>
                </thead>
                <tbody className="mono">
                  {events.map((e) => {
                    const m = EVENT_META[e.type] || { label: e.type, color: "#A1A1AA" };
                    return (
                      <tr key={e.id} onClick={() => e.cell_key && openCell(e.cell_key)}
                        className="border-b border-border/50 hover:bg-surface-elevated cursor-pointer">
                        <td className="px-3 py-1.5 text-muted-foreground">{fmtTime(e.timestamp)}</td>
                        <td className="px-3 py-1.5"><span style={{ color: m.color }}>{m.label}</span></td>
                        <td className="px-3 py-1.5">
                          <span className={e.severity === "critical" ? "text-signal-alert" : e.severity === "warning" ? "text-signal-unknown" : "text-muted-foreground"}>{e.severity}</span>
                        </td>
                        <td className="px-3 py-1.5 font-sans text-foreground/80">{e.message}</td>
                        <td className="px-3 py-1.5 text-muted-foreground">{e.cell_key || "—"}</td>
                      </tr>
                    );
                  })}
                  {events.length === 0 && <tr><td colSpan={5} className="text-center py-8 text-muted-foreground">Aucun événement</td></tr>}
                </tbody>
              </table>
            </ScrollArea>
          </div>
        </TabsContent>

        {/* CELLS */}
        <TabsContent value="cells" className="flex-1 min-h-0 mt-3">
          <div className="border border-border rounded-sm bg-surface h-full overflow-hidden">
            <ScrollArea className="h-full">
              <table className="w-full text-xs" data-testid="cells-table">
                <thead className="sticky top-0 bg-black/60 backdrop-blur-md border-b border-border">
                  <tr className="text-left text-muted-foreground">
                    {["Opérateur", "Cell ID", "LAC", "ARFCN", "Freq", "P.moy", "P.max", "Obs", "Conf.", "Statut"].map((h) => (
                      <th key={h} className="px-3 py-2 font-medium">{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody className="mono">
                  {cells.map((c) => (
                    <tr key={c.cell_key} onClick={() => openCell(c.cell_key)}
                      className="border-b border-border/50 hover:bg-surface-elevated cursor-pointer">
                      <td className="px-3 py-1.5"><span className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full" style={{ background: operatorColor(c.operator) }} />{c.operator}</span></td>
                      <td className="px-3 py-1.5">{c.cell_id}</td>
                      <td className="px-3 py-1.5">{c.lac}</td>
                      <td className="px-3 py-1.5 text-signal-active">{c.arfcn}</td>
                      <td className="px-3 py-1.5 text-muted-foreground">{c.frequency_mhz}</td>
                      <td className="px-3 py-1.5" style={{ color: powerColor(c.avg_power) }}>{fmtDbm(c.avg_power, "")}</td>
                      <td className="px-3 py-1.5 text-muted-foreground">{fmtDbm(c.max_power, "")}</td>
                      <td className="px-3 py-1.5">{c.observation_count}</td>
                      <td className="px-3 py-1.5" style={{ color: confidenceColor(c.confidence) }}>{(c.confidence * 100).toFixed(0)}%</td>
                      <td className="px-3 py-1.5"><span className={c.status === "active" ? "text-signal-trusted" : "text-signal-alert"}>{c.status}</span></td>
                    </tr>
                  ))}
                  {cells.length === 0 && <tr><td colSpan={10} className="text-center py-8 text-muted-foreground">Aucune cellule</td></tr>}
                </tbody>
              </table>
            </ScrollArea>
          </div>
        </TabsContent>

        {/* COMPARE */}
        <TabsContent value="compare" className="flex-1 min-h-0 mt-3">
          <div className="flex items-center gap-2 mb-3">
            <GitDiff size={16} className="text-primary" />
            <span className="text-xs text-muted-foreground">Comparer « {active.name} » avec</span>
            <Select value={compareB} onValueChange={setCompareB}>
              <SelectTrigger data-testid="compare-select" className="h-8 w-64 bg-surface-elevated border-border rounded-sm text-xs"><SelectValue placeholder="Choisir une session" /></SelectTrigger>
              <SelectContent className="bg-surface-elevated border-border">
                {sessions.filter((s) => s.id !== id).map((s) => <SelectItem key={s.id} value={s.id}>{s.name}</SelectItem>)}
              </SelectContent>
            </Select>
          </div>
          {cmp ? (
            <div className="grid grid-cols-3 gap-3 h-[calc(100%-3rem)]" data-testid="compare-results">
              <CompareCol title={`Commune (${cmp.common.length})`} keys={cmp.common} color="#10B981" cells={{ ...cmp.cells_a, ...cmp.cells_b }} onSelect={openCell} />
              <CompareCol title={`Seulement A (${cmp.only_a.length})`} keys={cmp.only_a} color="#06B6D4" cells={cmp.cells_a} onSelect={openCell} />
              <CompareCol title={`Seulement B (${cmp.only_b.length})`} keys={cmp.only_b} color="#F59E0B" cells={cmp.cells_b} onSelect={openCell} />
            </div>
          ) : (
            <div className="text-xs text-muted-foreground text-center py-10">Sélectionnez une seconde session pour comparer les cellules observées</div>
          )}
        </TabsContent>
      </Tabs>

      <CellDetailPanel cellKey={selected} open={panelOpen} onOpenChange={setPanelOpen} />
    </div>
  );
}

function CompareCol({ title, keys, color, cells, onSelect }) {
  return (
    <div className="border border-border rounded-sm bg-surface flex flex-col min-h-0">
      <div className="px-3 py-2 border-b border-border text-xs font-semibold" style={{ color }}>{title}</div>
      <ScrollArea className="flex-1">
        <div className="p-2 space-y-1">
          {keys.length === 0 && <div className="text-[11px] text-muted-foreground text-center py-4">—</div>}
          {keys.map((k) => {
            const c = cells[k];
            return (
              <button key={k} onClick={() => onSelect(k)} className="w-full text-left px-2 py-1 rounded-sm hover:bg-white/5 mono text-[11px]">
                <span style={{ color: operatorColor(c?.operator) }}>{c?.operator || "?"}</span>
                <span className="text-muted-foreground"> · {k}</span>
              </button>
            );
          })}
        </div>
      </ScrollArea>
    </div>
  );
}
