import React from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { operatorColor, confidenceColor, confidenceLabel, powerColor, fmtDate, fmtDbm } from "@/lib/format";
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetDescription } from "@/components/ui/sheet";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs";
import { Badge } from "@/components/ui/badge";
import { AreaChart, Area, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from "recharts";
import { fmtTime } from "@/lib/format";

function Row({ k, v, color }) {
  return (
    <div className="flex items-center justify-between py-1.5 border-b border-border/60">
      <span className="text-xs text-muted-foreground">{k}</span>
      <span className="text-xs mono font-medium" style={color ? { color } : {}}>{v}</span>
    </div>
  );
}

export function CellDetailPanel({ cellKey, open, onOpenChange }) {
  const { data: cell } = useQuery({
    queryKey: ["cell", cellKey],
    queryFn: () => api.cell(cellKey),
    enabled: !!cellKey && open,
    refetchInterval: 3000,
  });
  const { data: power = [] } = useQuery({
    queryKey: ["cell-power", cellKey],
    queryFn: () => api.cellPower(cellKey),
    enabled: !!cellKey && open,
    refetchInterval: 3000,
  });

  const chartData = power.map((p, i) => ({ i, t: fmtTime(p.timestamp), power: p.power_dbm }));

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="right" className="w-96 bg-surface border-border p-0 overflow-y-auto" data-testid="cell-detail-panel">
        <SheetTitle className="sr-only">Détail de la cellule</SheetTitle>
        <SheetDescription className="sr-only">Métadonnées, puissance et enrichissement de la cellule sélectionnée</SheetDescription>
        {cell && (
          <>
            <SheetHeader className="p-4 border-b border-border">
              <div className="flex items-center gap-2">
                <span className="w-3 h-3 rounded-full" style={{ background: operatorColor(cell.operator) }} />
                <SheetTitle className="font-sans text-base">{cell.operator}</SheetTitle>
                <Badge variant="outline" className={`ml-auto rounded-sm text-[10px] mono ${cell.status === "active" ? "text-signal-trusted border-signal-trusted/40" : "text-signal-alert border-signal-alert/40"}`}>
                  {cell.status === "active" ? "ACTIVE" : "LOST"}
                </Badge>
              </div>
              <p className="text-xs mono text-muted-foreground text-left">{cell.cell_key}</p>
            </SheetHeader>

            <Tabs defaultValue="meta" className="p-4">
              <TabsList className="grid grid-cols-3 bg-surface-elevated rounded-sm h-8">
                <TabsTrigger value="meta" data-testid="tab-meta" className="text-xs rounded-sm">Métadonnées</TabsTrigger>
                <TabsTrigger value="power" data-testid="tab-power" className="text-xs rounded-sm">Puissance</TabsTrigger>
                <TabsTrigger value="enrich" data-testid="tab-enrich" className="text-xs rounded-sm">Enrichi.</TabsTrigger>
              </TabsList>

              <TabsContent value="meta" className="mt-4">
                <Row k="Cell ID" v={cell.cell_id} />
                <Row k="LAC" v={cell.lac} />
                <Row k="MCC / MNC" v={`${cell.mcc} / ${cell.mnc}`} />
                <Row k="ARFCN" v={cell.arfcn} color="#06B6D4" />
                <Row k="Fréquence" v={`${cell.frequency_mhz} MHz`} />
                <Row k="Bande" v={cell.band} />
                <Row k="Observations" v={cell.observation_count} />
                <Row k="Puissance moy." v={fmtDbm(cell.avg_power)} color={powerColor(cell.avg_power)} />
                <Row k="Puissance max" v={fmtDbm(cell.max_power)} />
                <Row k="Vue en premier" v={fmtDate(cell.first_seen)} />
                <Row k="Vue en dernier" v={fmtDate(cell.last_seen)} />
                <div className="mt-4 p-3 rounded-sm bg-surface-elevated border border-border">
                  <div className="flex items-center justify-between mb-1.5">
                    <span className="text-xs text-muted-foreground">Confiance localisation</span>
                    <span className="text-xs mono font-semibold" style={{ color: confidenceColor(cell.confidence) }}>
                      {(cell.confidence * 100).toFixed(0)}% · {confidenceLabel(cell.confidence)}
                    </span>
                  </div>
                  <div className="h-1.5 bg-background rounded-full overflow-hidden">
                    <div className="h-full rounded-full transition-all" style={{ width: `${cell.confidence * 100}%`, background: confidenceColor(cell.confidence) }} />
                  </div>
                  <p className="text-[10px] text-muted-foreground mt-2 leading-relaxed">
                    Estimation heuristique indicative (RTL-SDR mono-récepteur). Non forensiquement exacte.
                  </p>
                  {cell.est_lat && (
                    <p className="text-[11px] mono text-foreground/70 mt-1.5">
                      ≈ {cell.est_lat}, {cell.est_lon}
                    </p>
                  )}
                </div>
              </TabsContent>

              <TabsContent value="power" className="mt-4">
                <div className="h-56 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={chartData} margin={{ top: 10, right: 8, left: -20, bottom: 0 }}>
                      <defs>
                        <linearGradient id="pwr" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="0%" stopColor="#06B6D4" stopOpacity={0.5} />
                          <stop offset="100%" stopColor="#06B6D4" stopOpacity={0} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                      <XAxis dataKey="i" tick={{ fontSize: 9, fill: "#71717a" }} />
                      <YAxis domain={[-115, -35]} tick={{ fontSize: 9, fill: "#71717a" }} />
                      <Tooltip contentStyle={{ background: "#1C1C1F", border: "1px solid rgba(255,255,255,0.1)", borderRadius: 4, fontSize: 11 }}
                        labelStyle={{ color: "#a1a1aa" }} formatter={(v) => [`${v} dBm`, "Puissance"]} />
                      <Area type="monotone" dataKey="power" stroke="#06B6D4" strokeWidth={1.5} fill="url(#pwr)" isAnimationActive={false} />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
                <p className="text-[10px] text-muted-foreground mt-2 text-center">{power.length} mesures de puissance</p>
              </TabsContent>

              <TabsContent value="enrich" className="mt-4">
                {cell.enrichment ? (
                  <>
                    <Row k="Source" v={cell.enrichment.source} />
                    <Row k="Radio" v={cell.enrichment.radio || "—"} />
                    <Row k="Portée est." v={cell.enrichment.range_m ? `${cell.enrichment.range_m} m` : "—"} />
                    <Row k="Échantillons" v={cell.enrichment.samples ?? "—"} />
                    <Row k="Trouvé" v={cell.enrichment.found ? "Oui" : "Non"}
                      color={cell.enrichment.found ? "#10B981" : "#EF4444"} />
                    <p className="text-[10px] text-muted-foreground mt-3 leading-relaxed">
                      Base publique de cellules. Peut être incomplète ou contradictoire — à corréler avec les mesures locales.
                    </p>
                  </>
                ) : (
                  <p className="text-xs text-muted-foreground py-8 text-center">Pas d'enrichissement disponible</p>
                )}
              </TabsContent>
            </Tabs>
          </>
        )}
      </SheetContent>
    </Sheet>
  );
}
