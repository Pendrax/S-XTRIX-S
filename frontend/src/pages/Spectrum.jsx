import React, { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useSession } from "@/context/SessionContext";
import { EmptyState } from "@/components/common";
import { operatorColor, powerColor, fmtTime } from "@/lib/format";
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, Cell as RCell, CartesianGrid } from "recharts";
import { ScrollArea } from "@/components/ui/scroll-area";
import { WaveTriangle } from "@phosphor-icons/react";

function powerHeat(dbm) {
  // -110 (cold) -> -40 (hot)
  const t = Math.max(0, Math.min(1, (dbm + 110) / 70));
  const stops = [
    [10, 12, 20], [6, 60, 90], [10, 150, 160], [40, 200, 120],
    [230, 200, 60], [240, 120, 40], [239, 68, 68],
  ];
  const i = Math.min(stops.length - 2, Math.floor(t * (stops.length - 1)));
  const f = t * (stops.length - 1) - i;
  const c = stops[i].map((v, k) => Math.round(v + (stops[i + 1][k] - v) * f));
  return `rgb(${c[0]},${c[1]},${c[2]})`;
}

function Waterfall({ observations }) {
  const { cols, rows } = useMemo(() => {
    const arfcns = [...new Set(observations.map((o) => o.arfcn))].sort((a, b) => a - b);
    const buckets = new Map();
    for (const o of observations) {
      const t = Math.floor(new Date(o.timestamp).getTime() / 2000);
      if (!buckets.has(t)) buckets.set(t, { t, cells: {} });
      const b = buckets.get(t);
      if (o.power_dbm != null) b.cells[o.arfcn] = Math.max(b.cells[o.arfcn] ?? -130, o.power_dbm);
    }
    const ordered = [...buckets.values()].sort((a, b) => a.t - b.t).slice(-30);
    return { cols: arfcns, rows: ordered };
  }, [observations]);

  if (!cols.length) return <div className="text-xs text-muted-foreground text-center py-10">En attente de trames…</div>;

  return (
    <div className="overflow-auto" data-testid="waterfall">
      <div className="inline-block min-w-full">
        <div className="flex sticky top-0 bg-surface z-10">
          <div className="w-16 shrink-0 text-[9px] text-muted-foreground px-1 py-1">temps \ ARFCN</div>
          {cols.map((a) => (
            <div key={a} className="w-6 shrink-0 text-center text-[8px] text-muted-foreground mono py-1">{a}</div>
          ))}
        </div>
        {rows.map((r) => (
          <div key={r.t} className="flex items-center">
            <div className="w-16 shrink-0 text-[9px] mono text-muted-foreground px-1">
              {fmtTime(new Date(r.t * 2000).toISOString())}
            </div>
            {cols.map((a) => {
              const p = r.cells[a];
              return (
                <div key={a} className="w-6 h-4 shrink-0 border-[0.5px] border-black/40"
                  title={p != null ? `ARFCN ${a} · ${p} dBm` : ""}
                  style={{ background: p != null ? powerHeat(p) : "#0c0c0f" }} />
              );
            })}
          </div>
        ))}
      </div>
    </div>
  );
}

export default function Spectrum() {
  const { active } = useSession();
  const id = active?.id;
  const running = active?.status === "running";

  const { data: spec } = useQuery({
    queryKey: ["spectrum", id], queryFn: () => api.spectrum(id),
    enabled: !!id, refetchInterval: running ? 2000 : 6000,
  });
  const { data: obs = [] } = useQuery({
    queryKey: ["obs-spec", id], queryFn: () => api.observations(id, 700),
    enabled: !!id, refetchInterval: running ? 2000 : 6000,
  });

  if (!active) return <EmptyState />;
  const bins = spec?.bins || [];
  const chartData = bins.map((b) => ({ ...b, label: `${b.frequency_mhz}`, level: b.power_dbm + 120 }));

  return (
    <div className="flex flex-col h-full p-3 gap-3">
      <div className="flex items-center gap-2 shrink-0">
        <WaveTriangle size={16} className="text-primary" />
        <span className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Analyseur de spectre — temps réel</span>
        <span className="ml-auto text-[11px] mono text-muted-foreground" data-testid="spectrum-ts">
          {bins.length} porteuses · maj {fmtTime(spec?.timestamp)} · {spec?.sample_size ?? 0} éch.
        </span>
      </div>

      {/* Spectrum bars */}
      <div className="border border-border bg-surface rounded-sm p-3 shrink-0" style={{ height: 260 }} data-testid="spectrum-chart">
        {chartData.length === 0 ? (
          <div className="h-full flex items-center justify-center text-xs text-muted-foreground">
            {running ? "En attente de porteuses…" : "Démarrez une session pour visualiser le spectre"}
          </div>
        ) : (
        <ResponsiveContainer width="100%" height="100%" minWidth={0}>
          <BarChart data={chartData} margin={{ top: 8, right: 8, left: -18, bottom: 4 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />
            <XAxis dataKey="label" tick={{ fontSize: 8, fill: "#71717a" }} interval={0} angle={-40} textAnchor="end" height={44} />
            <YAxis domain={[0, 80]} tick={{ fontSize: 9, fill: "#71717a" }}
              tickFormatter={(v) => `${v - 120}`} />
            <Tooltip contentStyle={{ background: "#1C1C1F", border: "1px solid rgba(255,255,255,0.1)", borderRadius: 4, fontSize: 11 }}
              formatter={(v, n, p) => [`${p.payload.power_dbm} dBm · pic ${p.payload.peak_dbm}`, `ARFCN ${p.payload.arfcn} (${p.payload.operator})`]}
              labelFormatter={(l) => `${l} MHz`} />
            <Bar dataKey="level" isAnimationActive={false} radius={[2, 2, 0, 0]}>
              {chartData.map((b) => <RCell key={b.arfcn} fill={operatorColor(b.operator)} />)}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
        )}
      </div>

      {/* Waterfall + table */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-3 flex-1 min-h-0">
        <div className="lg:col-span-2 border border-border bg-surface rounded-sm overflow-hidden min-h-0 flex flex-col">
          <div className="px-3 py-2 border-b border-border text-xs font-semibold uppercase tracking-wide text-muted-foreground shrink-0">
            Waterfall — temps × ARFCN × puissance
          </div>
          <div className="flex-1 min-h-0 p-2"><ScrollArea className="h-full"><Waterfall observations={obs} /></ScrollArea></div>
        </div>
        <div className="border border-border bg-surface rounded-sm overflow-hidden min-h-0 flex flex-col">
          <div className="px-3 py-2 border-b border-border text-xs font-semibold uppercase tracking-wide text-muted-foreground shrink-0">Porteuses détectées</div>
          <ScrollArea className="flex-1">
            <table className="w-full text-xs mono" data-testid="carrier-table">
              <thead className="sticky top-0 bg-black/60 backdrop-blur-md text-muted-foreground text-left">
                <tr>{["ARFCN", "MHz", "dBm", "Pic", "Op."].map((h) => <th key={h} className="px-2 py-1.5 font-medium">{h}</th>)}</tr>
              </thead>
              <tbody>
                {bins.map((b) => (
                  <tr key={b.arfcn} className="border-b border-border/40">
                    <td className="px-2 py-1 text-signal-active">{b.arfcn}</td>
                    <td className="px-2 py-1 text-muted-foreground">{b.frequency_mhz}</td>
                    <td className="px-2 py-1" style={{ color: powerColor(b.power_dbm) }}>{b.power_dbm}</td>
                    <td className="px-2 py-1 text-muted-foreground">{b.peak_dbm}</td>
                    <td className="px-2 py-1"><span className="inline-block w-2 h-2 rounded-full" style={{ background: operatorColor(b.operator) }} /></td>
                  </tr>
                ))}
                {bins.length === 0 && <tr><td colSpan={5} className="text-center py-6 text-muted-foreground">Aucune porteuse</td></tr>}
              </tbody>
            </table>
          </ScrollArea>
        </div>
      </div>
    </div>
  );
}
