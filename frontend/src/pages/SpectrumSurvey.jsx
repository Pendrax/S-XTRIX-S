import React, { useState, useMemo } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ScrollArea } from "@/components/ui/scroll-area";
import { ChartBar, Play, Stop, WarningCircle } from "@phosphor-icons/react";
import { toast } from "sonner";

function occColor(o) {
  if (o >= 0.6) return "#EF4444";
  if (o >= 0.25) return "#F59E0B";
  if (o > 0.02) return "#22D3EE";
  return "#3f5560";
}
const fmtT = (ts) => (ts ? new Date(ts * 1000).toLocaleTimeString() : "—");

function Spectrum({ spectrum, floor }) {
  const n = spectrum.length;
  const { min, max } = useMemo(() => {
    let mn = Infinity, mx = -Infinity;
    spectrum.forEach((b) => { mn = Math.min(mn, b.dbm, b.max_dbm); mx = Math.max(mx, b.max_dbm); });
    if (!isFinite(mn)) { mn = -80; mx = -20; }
    return { min: mn - 2, max: mx + 2 };
  }, [spectrum]);
  const W = 1000, H = 240;
  const y = (v) => H - ((v - min) / (max - min || 1)) * H;
  const bw = n > 0 ? W / n : 1;
  const maxPath = spectrum.map((b, i) => `${i === 0 ? "M" : "L"}${(i * bw).toFixed(1)},${y(b.max_dbm).toFixed(1)}`).join(" ");
  return (
    <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="w-full h-full" data-testid="survey-chart">
      {floor != null && <line x1="0" x2={W} y1={y(floor)} y2={y(floor)} stroke="#52525b" strokeWidth="1" strokeDasharray="4 4" />}
      {spectrum.map((b, i) => (
        <rect key={i} x={(i * bw).toFixed(1)} width={Math.max(bw - 0.3, 0.6).toFixed(2)}
          y={y(b.dbm).toFixed(1)} height={Math.max(H - y(b.dbm), 0).toFixed(1)} fill={occColor(b.occupancy)} opacity="0.85" />
      ))}
      {n > 1 && <path d={maxPath} fill="none" stroke="#e4e4e7" strokeWidth="1" opacity="0.5" />}
    </svg>
  );
}

export default function SpectrumSurvey() {
  const qc = useQueryClient();
  const { data: st } = useQuery({ queryKey: ["survey-status"], queryFn: api.surveyStatus, refetchInterval: 3000 });
  const { data } = useQuery({ queryKey: ["survey-data"], queryFn: api.surveyData, refetchInterval: 1500 });
  const running = !!st?.running;
  const installed = !!st?.installed;
  const backends = st?.backends?.backends || [];
  const wideBands = st?.wide_bands || {};

  const [device, setDevice] = useState("rtl-sdr");
  const [band, setBand] = useState("");
  const [lo, setLo] = useState("");
  const [hi, setHi] = useState("");
  const [binKhz, setBinKhz] = useState("50");

  const toggle = useMutation({
    mutationFn: () => {
      if (running) return api.surveyStop();
      const body = { device, bin_khz: parseFloat(binKhz) || 50 };
      if (band) body.band = band;
      else { if (lo) body.lo_mhz = parseFloat(lo); if (hi) body.hi_mhz = parseFloat(hi); }
      return api.surveyStart(body);
    },
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["survey-status"] }); toast[running ? "info" : "success"](running ? "Survey arrêté" : "Survey spectre démarré"); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Impossible de démarrer le survey"),
  });

  const spectrum = data?.spectrum || [];
  const emitters = data?.emitters || [];
  const alerts = data?.alerts || [];

  return (
    <div className="flex h-full min-h-0" data-testid="survey-page">
      <div className="flex-1 flex flex-col min-w-0">
        <div className="px-4 py-2.5 border-b border-border flex items-center gap-2 flex-wrap">
          <ChartBar size={16} weight={running ? "fill" : "regular"} className={running ? "text-signal-active" : "text-primary"} />
          <span className="text-sm font-semibold">Survey spectre large bande</span>
          {running && <span data-testid="survey-live" className="text-[10px] mono px-1.5 py-0.5 rounded-sm border border-signal-active/40 text-signal-active flex items-center gap-1"><span className="w-1.5 h-1.5 rounded-full bg-signal-active animate-pulse" /> BALAYAGE</span>}
          <span className="ml-auto text-[10px] mono text-muted-foreground">{st?.sweeps ?? 0} balayages · plancher {st?.floor_dbm ?? "—"} dBm</span>
        </div>

        <div className="px-4 py-2 border-b border-border flex items-center gap-2 flex-wrap" data-testid="survey-controls">
          <select data-testid="survey-device" value={device} onChange={(e) => setDevice(e.target.value)} disabled={running}
            className="h-8 bg-surface-elevated border border-border rounded-sm mono text-xs px-2">
            {backends.map((b) => <option key={b.id} value={b.id} disabled={!b.available}>{b.label}{b.available ? "" : " (absent)"}</option>)}
          </select>
          <select data-testid="survey-band" value={band} onChange={(e) => setBand(e.target.value)} disabled={running}
            className="h-8 bg-surface-elevated border border-border rounded-sm mono text-xs px-2 max-w-[200px]">
            <option value="">Plage manuelle…</option>
            {Object.entries(wideBands).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
          </select>
          {!band && <>
            <Input data-testid="survey-lo" value={lo} onChange={(e) => setLo(e.target.value)} placeholder="lo MHz" disabled={running} className="h-8 w-24 bg-surface-elevated border-border rounded-sm mono text-xs" />
            <Input data-testid="survey-hi" value={hi} onChange={(e) => setHi(e.target.value)} placeholder="hi MHz" disabled={running} className="h-8 w-24 bg-surface-elevated border-border rounded-sm mono text-xs" />
          </>}
          <Input data-testid="survey-bin" value={binKhz} onChange={(e) => setBinKhz(e.target.value)} placeholder="bin kHz" disabled={running} className="h-8 w-24 bg-surface-elevated border-border rounded-sm mono text-xs" />
          <Button data-testid="survey-toggle" size="sm" onClick={() => toggle.mutate()} disabled={!installed && !running} variant={running ? "destructive" : "default"} className="h-8 gap-1.5 rounded-sm">
            {running ? <><Stop size={14} weight="fill" /> Stop</> : <><Play size={14} weight="fill" /> Lancer</>}
          </Button>
        </div>

        {!installed && !running && (
          <div className="mx-4 mt-2 text-[11px] text-signal-alert bg-signal-alert/10 border border-signal-alert/30 rounded-sm px-2 py-1.5" data-testid="survey-unavailable">
            Aucun outil de balayage (<b>rtl_power</b> / <b>hackrf_sweep</b> / <b>soapy_power</b>) — matériel SDR requis (local). Indisponible dans le cloud.
          </div>
        )}
        {st?.error && <div className="mx-4 mt-2 text-[10px] mono text-signal-alert" data-testid="survey-error">Erreur : {st.error}</div>}

        <div className="flex-1 min-h-0 p-4">
          <div className="h-full border border-border bg-surface rounded-sm p-3 flex flex-col">
            <div className="flex items-center gap-3 mb-2 text-[10px] uppercase tracking-wider text-muted-foreground">
              <span>Occupation du spectre {st?.range_mhz ? `· ${st.range_mhz[0]}–${st.range_mhz[1]} MHz` : ""}</span>
              <span className="ml-auto flex items-center gap-2">
                <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-sm" style={{ background: "#22D3EE" }} />faible</span>
                <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-sm" style={{ background: "#F59E0B" }} />moyenne</span>
                <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-sm" style={{ background: "#EF4444" }} />forte</span>
              </span>
            </div>
            <div className="flex-1 min-h-0">
              {spectrum.length ? <Spectrum spectrum={spectrum} floor={data?.floor_dbm} /> : (
                <div className="h-full flex items-center justify-center text-muted-foreground text-xs" data-testid="survey-empty">
                  Lancez un balayage pour construire la carte d'occupation du spectre.
                </div>
              )}
            </div>
          </div>
        </div>
      </div>

      <div className="w-80 shrink-0 border-l border-border flex flex-col" data-testid="survey-side">
        <div className="px-4 h-11 shrink-0 flex items-center gap-2 border-b border-border">
          <WarningCircle size={14} className="text-signal-warning" />
          <span className="text-[10px] uppercase tracking-widest mono text-muted-foreground">Nouveaux émetteurs</span>
          <span className="ml-auto text-[10px] mono text-muted-foreground">{alerts.length}</span>
        </div>
        <ScrollArea className="h-[38%] shrink-0">
          <div className="p-2 space-y-1" data-testid="survey-alerts">
            {alerts.length === 0 ? <div className="text-[11px] text-muted-foreground text-center py-6 px-3">Aucun émetteur nouveau détecté.</div> :
              alerts.map((a, i) => (
                <div key={`${a.freq_mhz}-${a.ts}-${i}`} data-testid="survey-alert" className="border rounded-sm px-2 py-1 flex items-center gap-2" style={{ borderColor: "#F59E0B55", background: "#F59E0B0d" }}>
                  <span className="text-[11px] mono text-signal-warning">{a.freq_mhz} MHz</span>
                  <span className="text-[10px] mono text-muted-foreground">{a.peak_dbm} dBm · SNR {a.snr_db}</span>
                  <span className="ml-auto text-[9px] mono text-muted-foreground">{fmtT(a.ts)}</span>
                </div>
              ))}
          </div>
        </ScrollArea>
        <div className="px-4 h-9 shrink-0 flex items-center gap-2 border-t border-b border-border">
          <span className="text-[10px] uppercase tracking-widest mono text-muted-foreground">Émetteurs détectés</span>
          <span className="ml-auto text-[10px] mono text-muted-foreground">{emitters.length}</span>
        </div>
        <ScrollArea className="flex-1">
          <div className="divide-y divide-border/40" data-testid="survey-emitters">
            {emitters.length === 0 ? <div className="text-[11px] text-muted-foreground text-center py-8 px-3">—</div> :
              emitters.map((e, i) => (
                <div key={`${e.freq_mhz}-${i}`} data-testid="survey-emitter" className="px-3 py-1.5 text-[11px] mono hover:bg-white/5 flex items-center gap-2">
                  <span className="text-signal-active w-24">{e.freq_mhz} MHz</span>
                  <span className="text-muted-foreground w-16 text-right">{e.peak_dbm} dBm</span>
                  <span className="text-muted-foreground ml-auto">SNR {e.snr_db}</span>
                </div>
              ))}
          </div>
        </ScrollArea>
      </div>
    </div>
  );
}
