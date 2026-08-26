import React, { useState, useEffect } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { ShieldWarning, Play, Stop, Gear, Trash, WarningCircle, Lightning, Broadcast } from "@phosphor-icons/react";
import { toast } from "sonner";

const TYPES = {
  active_probe: { label: "Sonde active / DF", color: "#EF4444" },
  targeted_monitoring: { label: "Écoute ciblée", color: "#F97316" },
  sequential_scan: { label: "Balayage séquentiel", color: "#EAB308" },
  random_scan: { label: "Balayage aléatoire", color: "#38BDF8" },
};
const sevColor = (s) => ({ critical: "#EF4444", high: "#F97316", warning: "#EAB308", info: "#64748B" }[s] || "#64748B");

function Stat({ label, value, tone }) {
  return (
    <div className="border border-border rounded-sm px-3 py-2 bg-surface min-w-[86px]">
      <div className="text-[9px] uppercase tracking-wider text-muted-foreground">{label}</div>
      <div className={`mono text-lg font-bold ${tone || "text-foreground"}`}>{value}</div>
    </div>
  );
}

export default function Surveillance() {
  const qc = useQueryClient();
  const [showCfg, setShowCfg] = useState(false);
  const [device, setDevice] = useState("");
  const [bands, setBands] = useState([]);
  const [hydrated, setHydrated] = useState(false);

  const { data: st } = useQuery({ queryKey: ["surv-status"], queryFn: api.surveillanceStatus, refetchInterval: 3000 });
  const { data: dd } = useQuery({ queryKey: ["surv-dets"], queryFn: () => api.surveillanceDetections({ limit: 300 }), refetchInterval: 3000 });

  useEffect(() => {
    if (st && !hydrated) { setDevice(st.device || "hackrf"); setBands(st.bands || []); setHydrated(true); }
  }, [st, hydrated]);

  const backends = st?.backends?.backends || [];
  const wideBands = st?.backends?.wide_bands || {};
  const curBackend = backends.find((b) => b.id === (device || st?.device));
  const running = !!st?.running;
  const dets = dd?.detections || [];
  const devices = dd?.devices || [];
  const byType = dd?.by_type || {};

  const saveM = useMutation({ mutationFn: () => api.surveillanceConfig({ device, bands }), onSuccess: () => { toast.success("Configuration enregistrée"); qc.invalidateQueries({ queryKey: ["surv-status"] }); setShowCfg(false); }, onError: (e) => toast.error(e?.response?.data?.detail || "Erreur") });
  const startM = useMutation({ mutationFn: api.surveillanceStart, onSuccess: () => { toast.success("Surveillance active"); qc.invalidateQueries({ queryKey: ["surv-status"] }); }, onError: (e) => toast.error(e?.response?.data?.detail || "Démarrage impossible") });
  const stopM = useMutation({ mutationFn: api.surveillanceStop, onSuccess: () => { toast.info("Surveillance arrêtée"); qc.invalidateQueries({ queryKey: ["surv-status"] }); } });
  const clearM = useMutation({ mutationFn: api.surveillanceClear, onSuccess: () => { toast.info("Détections effacées"); qc.invalidateQueries({ queryKey: ["surv-dets"] }); } });
  const testM = useMutation({
    mutationFn: () => {
      const sigs = Array.from({ length: 45 }, (_, i) => ({ freq_mhz: 925.0 + i, peak_dbm: -60, bandwidth_khz: 25 }));
      sigs.push({ freq_mhz: 1800.5, peak_dbm: -15, bandwidth_khz: 50, snr_db: 40 });
      return api.surveillanceIngest({ signals: sigs });
    },
    onSuccess: (r) => { toast.success(`${r.detections.length} détection(s) — trame test`); qc.invalidateQueries({ queryKey: ["surv-dets"] }); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Erreur"),
  });

  const toggleBand = (b) => setBands((p) => (p.includes(b) ? p.filter((x) => x !== b) : [...p, b]));

  return (
    <div className="flex flex-col h-full min-h-0" data-testid="surveillance-page">
      <div className="px-4 py-2.5 border-b border-border flex items-center gap-3 flex-wrap">
        <ShieldWarning size={16} className="text-primary" weight="duotone" />
        <span className="text-sm font-semibold">Contre-surveillance (TSCM)</span>
        <span data-testid="surv-status" className={`text-[10px] mono px-1.5 py-0.5 rounded-sm border ${running ? "border-signal-active/40 text-signal-active" : "border-border text-muted-foreground"}`}>
          {running ? `EN VEILLE · ${st.sweeps} balayage(s)` : "arrêté"}
        </span>
        <span className="text-[10px] mono text-muted-foreground">{st?.tracked_devices || 0} appareil(s) suivi(s)</span>
        <div className="ml-auto flex items-center gap-2">
          <Button data-testid="surv-test-btn" size="sm" variant="outline" onClick={() => testM.mutate()} disabled={testM.isPending}
            className="h-7 gap-1.5 rounded-sm text-[11px]"><Lightning size={13} /> Trame test</Button>
          {running ? (
            <Button data-testid="surv-stop-btn" size="sm" variant="outline" onClick={() => stopM.mutate()} className="h-7 gap-1.5 rounded-sm text-[11px] border-signal-alert/50 text-signal-alert"><Stop size={13} /> Arrêter</Button>
          ) : (
            <Button data-testid="surv-start-btn" size="sm" onClick={() => startM.mutate()} disabled={startM.isPending || !curBackend?.available} className="h-7 gap-1.5 rounded-sm text-[11px]"><Play size={13} weight="fill" /> Démarrer</Button>
          )}
          <Button data-testid="surv-clear-btn" size="sm" variant="outline" onClick={() => clearM.mutate()} disabled={dets.length === 0} className="h-7 gap-1.5 rounded-sm text-[11px]"><Trash size={13} /> Effacer</Button>
          <button data-testid="surv-config-btn" onClick={() => setShowCfg((v) => !v)} className={`w-7 h-7 flex items-center justify-center rounded-sm border border-border hover:bg-white/5 transition-colors ${showCfg ? "text-primary" : "text-muted-foreground"}`}><Gear size={15} /></button>
        </div>
      </div>

      {showCfg && (
        <div className="px-4 py-3 border-b border-border bg-surface space-y-3" data-testid="surv-config">
          <div className="flex items-end gap-3 flex-wrap">
            <div className="w-44">
              <label className="text-[9px] uppercase tracking-wider text-muted-foreground">SDR large bande</label>
              <Select value={device} onValueChange={setDevice} disabled={running}>
                <SelectTrigger data-testid="surv-device" className="h-9 mt-0.5 rounded-sm text-xs mono bg-surface border-border"><SelectValue /></SelectTrigger>
                <SelectContent className="bg-surface-elevated border-border">
                  {backends.map((b) => <SelectItem key={b.id} value={b.id} className="text-xs mono">{b.label}{b.available ? "" : " · indispo"}</SelectItem>)}
                </SelectContent>
              </Select>
            </div>
            <Button data-testid="surv-save" size="sm" onClick={() => saveM.mutate()} disabled={saveM.isPending} className="h-9 rounded-sm">Enregistrer</Button>
            {!curBackend?.available && <span className="text-[10px] mono text-signal-alert flex items-center gap-1"><WarningCircle size={12} /> {curBackend?.tool} requis (local · ./install-wideband.sh)</span>}
          </div>
          <div>
            <label className="text-[9px] uppercase tracking-wider text-muted-foreground">Bandes surveillées (LTE / 5G / WiFi)</label>
            <div className="flex flex-wrap gap-1.5 mt-1" data-testid="surv-bands">
              {Object.entries(wideBands).map(([k, v]) => (
                <button key={k} onClick={() => toggleBand(k)} data-testid={`surv-band-${k}`}
                  className={`text-[10px] mono px-1.5 py-0.5 rounded-sm border transition-colors ${bands.includes(k) ? "border-primary bg-primary/15 text-primary" : "border-border text-muted-foreground hover:bg-white/5"}`}>
                  {v.label}
                </button>
              ))}
            </div>
          </div>
          <p className="text-[10px] text-muted-foreground leading-snug">Détecte les scanners hostiles qui vous surveillent : balayage séquentiel/aléatoire, écoute ciblée soutenue et sondes actives (matériel de radiogoniométrie). Empreinte chaque appareil et calcule un score de menace. Le balayage live nécessite le SDR (local) ; utilisez « Trame test » pour valider l'analyseur.</p>
        </div>
      )}

      <div className="flex-1 flex min-h-0">
        {/* detections feed */}
        <div className="flex-1 min-w-0 border-r border-border flex flex-col">
          <div className="px-3 py-2 border-b border-border flex items-center gap-2 flex-wrap">
            <span className="text-[10px] uppercase tracking-wider text-muted-foreground">Détections ({dets.length})</span>
            {Object.entries(TYPES).map(([k, v]) => (
              <span key={k} className="flex items-center gap-1 text-[10px] mono text-muted-foreground">
                <span className="w-2 h-2 rounded-full" style={{ background: v.color }} /> {v.label} ({byType[k] || 0})
              </span>
            ))}
          </div>
          <ScrollArea className="flex-1">
            <div className="p-3 space-y-1.5" data-testid="surv-detections">
              {dets.length === 0 ? (
                <div className="text-center py-16 text-muted-foreground">
                  <ShieldWarning size={30} className="mx-auto mb-3 opacity-40" />
                  <p className="text-sm">Aucun scanner hostile détecté</p>
                  <p className="text-[11px] mt-1">Démarrez la surveillance (SDR local) ou lancez une « Trame test ».</p>
                </div>
              ) : dets.map((d, i) => {
                const t = TYPES[d.type] || { label: d.type, color: "#64748B" };
                return (
                  <div key={`${d.device_id}-${d.ts}-${i}`} data-testid={`surv-det-${i}`} className="border border-border rounded-sm p-2 bg-surface flex items-center gap-3">
                    <span className="w-2.5 h-2.5 rounded-full shrink-0" style={{ background: t.color }} />
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2 text-[11px] mono">
                        <span className="text-foreground font-semibold">{t.label}</span>
                        <span className="text-signal-active">{d.freq_mhz} MHz</span>
                        <span className="text-muted-foreground">{d.peak_dbm} dBm</span>
                        <span className="text-muted-foreground">{d.class_label}</span>
                      </div>
                      <div className="mono text-[10px] text-muted-foreground truncate">{d.device_id} · persistance {d.persistence}{d.extra?.hop_rate ? ` · ${d.extra.hop_rate} sauts/s` : ""}{d.extra?.dwell_s ? ` · ${d.extra.dwell_s}s` : ""}</div>
                    </div>
                    <div className="text-right shrink-0">
                      <div className="mono text-lg font-bold" style={{ color: sevColor(d.severity) }} data-testid={`surv-threat-${i}`}>{d.threat_score}</div>
                      <div className="text-[8px] uppercase tracking-wider text-muted-foreground">menace/10</div>
                    </div>
                  </div>
                );
              })}
            </div>
          </ScrollArea>
        </div>

        {/* tracked devices */}
        <div className="w-72 shrink-0 flex flex-col">
          <div className="px-3 py-2 border-b border-border flex items-center gap-1.5 text-[10px] uppercase tracking-wider text-muted-foreground"><Broadcast size={13} /> Appareils empreintés ({devices.length})</div>
          <ScrollArea className="flex-1">
            <div className="p-3 space-y-2" data-testid="surv-devices">
              {devices.length === 0 ? (
                <div className="text-[11px] text-muted-foreground text-center py-8">Aucun émetteur empreinté.</div>
              ) : devices.map((dev) => (
                <div key={dev.device_id} className="border border-border rounded-sm p-2 bg-surface">
                  <div className="mono text-[11px] text-foreground font-semibold truncate">{dev.device_id}</div>
                  <div className="mono text-[10px] text-muted-foreground mt-0.5">{dev.count} détection(s)</div>
                  <div className="flex flex-wrap gap-1 mt-1">
                    {Object.entries(dev.behaviors || {}).map(([b, n]) => (
                      <span key={b} className="text-[9px] mono px-1 py-0.5 rounded-sm border border-border" style={{ color: (TYPES[b] || {}).color }}>{(TYPES[b] || {}).label || b} ×{n}</span>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </ScrollArea>
        </div>
      </div>
    </div>
  );
}
