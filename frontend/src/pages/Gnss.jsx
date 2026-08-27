import React, { useMemo } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { GpsFix, Play, Stop, WarningOctagon } from "@phosphor-icons/react";
import { toast } from "sonner";

const STATUS_META = {
  idle: { label: "AU REPOS", color: "#71717A" },
  learning: { label: "APPRENTISSAGE", color: "#22D3EE" },
  nominal: { label: "NOMINAL", color: "#10B981" },
  jamming: { label: "BROUILLAGE", color: "#EF4444" },
  anomaly: { label: "ANOMALIE", color: "#F97316" },
};
const fmtT = (ts) => (ts ? new Date(ts * 1000).toLocaleTimeString() : "—");

function PowerChart({ series, baseline }) {
  const W = 1000, H = 220;
  const { min, max } = useMemo(() => {
    let mn = Infinity, mx = -Infinity;
    series.forEach((s) => { mn = Math.min(mn, s.power_dbm); mx = Math.max(mx, s.power_dbm); });
    if (baseline != null) { mn = Math.min(mn, baseline); mx = Math.max(mx, baseline + 16); }
    if (!isFinite(mn)) { mn = -60; mx = -10; }
    return { min: mn - 3, max: mx + 3 };
  }, [series, baseline]);
  const n = series.length;
  const x = (i) => (n <= 1 ? 0 : (i / (n - 1)) * W);
  const y = (v) => H - ((v - min) / (max - min || 1)) * H;
  const path = series.map((s, i) => `${i === 0 ? "M" : "L"}${x(i).toFixed(1)},${y(s.power_dbm).toFixed(1)}`).join(" ");
  return (
    <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="w-full h-full" data-testid="gnss-chart">
      {baseline != null && <>
        <line x1="0" x2={W} y1={y(baseline)} y2={y(baseline)} stroke="#10B981" strokeWidth="1" strokeDasharray="5 4" opacity="0.6" />
        <line x1="0" x2={W} y1={y(baseline + 8)} y2={y(baseline + 8)} stroke="#EF4444" strokeWidth="1" strokeDasharray="3 5" opacity="0.5" />
      </>}
      {n > 1 && <path d={path} fill="none" stroke="#22D3EE" strokeWidth="1.5" />}
    </svg>
  );
}

export default function Gnss() {
  const qc = useQueryClient();
  const { data: st } = useQuery({ queryKey: ["gnss-status"], queryFn: api.gnssStatus, refetchInterval: 2500 });
  const { data } = useQuery({ queryKey: ["gnss-data"], queryFn: api.gnssData, refetchInterval: 1500 });
  const running = !!st?.running;
  const installed = !!st?.installed;
  const status = st?.status || "idle";
  const meta = STATUS_META[status] || STATUS_META.idle;
  const series = data?.series || [];
  const alerts = data?.alerts || [];
  const last = st?.last;

  const toggle = useMutation({
    mutationFn: () => (running ? api.gnssStop() : api.gnssStart({})),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["gnss-status"] }); toast[running ? "info" : "success"](running ? "Moniteur GNSS arrêté" : "Moniteur GNSS L1 démarré"); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Impossible de démarrer le moniteur GNSS"),
  });

  return (
    <div className="flex h-full min-h-0" data-testid="gnss-page">
      <div className="flex-1 flex flex-col min-w-0">
        <div className="px-4 py-2.5 border-b border-border flex items-center gap-2 flex-wrap">
          <GpsFix size={16} weight={running ? "fill" : "regular"} className={running ? "text-primary" : "text-muted-foreground"} />
          <span className="text-sm font-semibold">Brouillage / spoofing GNSS</span>
          <span className="text-[10px] mono text-muted-foreground">GPS L1 · {st?.l1_mhz ?? 1575.42} MHz · passif</span>
          <span data-testid="gnss-status-badge" className="text-[10px] mono px-2 py-0.5 rounded-sm border flex items-center gap-1"
            style={{ borderColor: meta.color + "66", color: meta.color, background: meta.color + "14" }}>
            {(status === "jamming" || status === "anomaly") && <WarningOctagon size={11} weight="fill" />}
            {meta.label}
          </span>
          <Button data-testid="gnss-toggle" size="sm" onClick={() => toggle.mutate()} disabled={!installed && !running} variant={running ? "destructive" : "default"} className="h-8 gap-1.5 rounded-sm ml-auto">
            {running ? <><Stop size={14} weight="fill" /> Stop</> : <><Play size={14} weight="fill" /> Lancer</>}
          </Button>
        </div>

        <div className="px-4 py-2 border-b border-border grid grid-cols-4 gap-2 text-center" data-testid="gnss-stats">
          <div className="border border-border rounded-sm py-1.5 bg-surface"><div className="mono text-lg font-bold" style={{ color: meta.color }}>{meta.label}</div><div className="text-[10px] uppercase tracking-wider text-muted-foreground">État</div></div>
          <div className="border border-border rounded-sm py-1.5 bg-surface"><div className="mono text-lg font-bold text-primary">{st?.baseline_dbm ?? "—"}</div><div className="text-[10px] uppercase tracking-wider text-muted-foreground">Repère dBm</div></div>
          <div className="border border-border rounded-sm py-1.5 bg-surface"><div className="mono text-lg font-bold">{last?.power_dbm ?? "—"}</div><div className="text-[10px] uppercase tracking-wider text-muted-foreground">Puissance L1</div></div>
          <div className="border border-border rounded-sm py-1.5 bg-surface"><div className="mono text-lg font-bold text-signal-alert">{st?.alerts ?? 0}</div><div className="text-[10px] uppercase tracking-wider text-muted-foreground">Alertes</div></div>
        </div>

        {!installed && !running && (
          <div className="mx-4 mt-2 text-[11px] text-signal-alert bg-signal-alert/10 border border-signal-alert/30 rounded-sm px-2 py-1.5" data-testid="gnss-unavailable">
            <b>rtl_power</b> introuvable — RTL-SDR requis (local Ubuntu). Indisponible dans le cloud.
          </div>
        )}
        {st?.error && <div className="mx-4 mt-2 text-[10px] mono text-signal-alert" data-testid="gnss-error">Erreur : {st.error}</div>}

        <div className="flex-1 min-h-0 p-4">
          <div className="h-full border border-border bg-surface rounded-sm p-3 flex flex-col">
            <div className="flex items-center gap-3 mb-2 text-[10px] uppercase tracking-wider text-muted-foreground">
              <span>Puissance dans la bande L1 (temps)</span>
              <span className="ml-auto flex items-center gap-2">
                <span className="flex items-center gap-1"><span className="w-3 h-0.5" style={{ background: "#22D3EE" }} />puissance</span>
                <span className="flex items-center gap-1"><span className="w-3 h-0.5" style={{ background: "#10B981" }} />repère</span>
                <span className="flex items-center gap-1"><span className="w-3 h-0.5" style={{ background: "#EF4444" }} />seuil brouillage</span>
              </span>
            </div>
            <div className="flex-1 min-h-0">
              {series.length ? <PowerChart series={series} baseline={data?.baseline_dbm} /> : (
                <div className="h-full flex items-center justify-center text-muted-foreground text-xs" data-testid="gnss-empty">
                  Lancez le moniteur pour surveiller le brouillage / spoofing GPS L1.
                </div>
              )}
            </div>
          </div>
        </div>
      </div>

      <div className="w-80 shrink-0 border-l border-border flex flex-col" data-testid="gnss-alerts-panel">
        <div className="px-4 h-11 shrink-0 flex items-center gap-2 border-b border-border">
          <WarningOctagon size={14} className="text-signal-alert" />
          <span className="text-[10px] uppercase tracking-widest mono text-muted-foreground">Alertes GNSS</span>
          <span className="ml-auto text-[10px] mono text-muted-foreground">{alerts.length}</span>
        </div>
        <ScrollArea className="flex-1">
          <div className="p-2 space-y-1" data-testid="gnss-alerts">
            {alerts.length === 0 ? (
              <div className="text-[11px] text-muted-foreground text-center py-12 px-3 leading-snug">
                Aucune interférence détectée. Un pic de puissance dans la bande L1 déclenchera une alerte de brouillage.
              </div>
            ) : alerts.map((a, i) => {
              const col = a.status === "jamming" ? "#EF4444" : "#F97316";
              return (
                <div key={`${a.ts}-${i}`} data-testid="gnss-alert" className="border rounded-sm px-2 py-1.5 flex items-start gap-2" style={{ borderColor: col + "55", background: col + "0d" }}>
                  <WarningOctagon size={13} weight="fill" style={{ color: col }} className="mt-0.5 shrink-0" />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className="text-[9px] mono uppercase" style={{ color: col }}>{STATUS_META[a.status]?.label || a.status}</span>
                      <span className="text-[9px] mono text-muted-foreground ml-auto">{fmtT(a.ts)}</span>
                    </div>
                    <div className="text-[11px] text-foreground/90 leading-snug">{a.message}</div>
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
