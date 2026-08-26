import React, { useState, useEffect } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { EmptyState } from "@/components/EmptyState";
import { Broadcast, Play, Stop, Gear, SpeakerHigh, UsersThree, Stack } from "@phosphor-icons/react";
import { toast } from "sonner";

function Stat({ label, value, tone }) {
  return (
    <div className="border border-border rounded-sm px-3 py-2 bg-surface min-w-[92px]">
      <div className="text-[9px] uppercase tracking-wider text-muted-foreground">{label}</div>
      <div className={`mono text-lg font-bold ${tone || "text-foreground"}`}>{value}</div>
    </div>
  );
}

export default function GopherTrunk() {
  const qc = useQueryClient();
  const [showCfg, setShowCfg] = useState(false);
  const [baseUrl, setBaseUrl] = useState("");
  const [configPath, setConfigPath] = useState("");
  const [hydrated, setHydrated] = useState(false);

  const { data: st } = useQuery({ queryKey: ["gt-status"], queryFn: api.gophertrunkStatus, refetchInterval: 3000 });
  const reachable = !!st?.reachable;
  const { data: cd } = useQuery({ queryKey: ["gt-calls"], queryFn: () => api.gophertrunkCalls(100), refetchInterval: 4000, enabled: reachable });
  const { data: sysd } = useQuery({ queryKey: ["gt-systems"], queryFn: api.gophertrunkSystems, refetchInterval: 10000, enabled: reachable });
  const { data: tgd } = useQuery({ queryKey: ["gt-tg"], queryFn: api.gophertrunkTalkgroups, refetchInterval: 10000, enabled: reachable });

  useEffect(() => {
    if (st && !hydrated) { setBaseUrl(st.base_url || "http://localhost:8080"); setConfigPath(st.config_path || ""); setHydrated(true); }
  }, [st, hydrated]);

  const saveM = useMutation({ mutationFn: () => api.gophertrunkConfig({ base_url: baseUrl, config_path: configPath }), onSuccess: () => { toast.success("Configuration enregistrée"); qc.invalidateQueries({ queryKey: ["gt-status"] }); setShowCfg(false); }, onError: (e) => toast.error(e?.response?.data?.detail || "Erreur") });
  const startM = useMutation({ mutationFn: api.gophertrunkStart, onSuccess: () => { toast.success("GopherTrunk démarré"); qc.invalidateQueries({ queryKey: ["gt-status"] }); }, onError: (e) => toast.error(e?.response?.data?.detail || "Démarrage impossible") });
  const stopM = useMutation({ mutationFn: api.gophertrunkStop, onSuccess: () => { toast.info("GopherTrunk arrêté"); qc.invalidateQueries({ queryKey: ["gt-status"] }); } });

  const calls = cd?.calls || [];
  const systems = sysd?.systems || [];
  const talkgroups = tgd?.talkgroups || [];
  const running = !!st?.running;
  const binaryPresent = !!st?.binary_present;
  const activeCalls = calls.filter((c) => c.active || c.state === "active" || (!c.end_time && !c.ended_at && c.start_time));

  return (
    <div className="flex flex-col h-full min-h-0" data-testid="gophertrunk-page">
      <div className="px-4 py-2.5 border-b border-border flex items-center gap-3 flex-wrap">
        <Broadcast size={16} className="text-primary" weight="duotone" />
        <span className="text-sm font-semibold">GopherTrunk — Radio numérique trunked</span>
        <span data-testid="gt-status" className={`text-[10px] mono px-1.5 py-0.5 rounded-sm border ${reachable ? "border-signal-active/40 text-signal-active" : "border-border text-muted-foreground"}`}>
          {reachable ? (running ? "EN LIGNE · DÉMON LOCAL" : "EN LIGNE") : "hors ligne"}
        </span>
        {st?.health?.version && <span className="text-[10px] mono text-muted-foreground">v{st.health.version}</span>}
        <div className="ml-auto flex items-center gap-2">
          {running ? (
            <Button data-testid="gt-stop-btn" size="sm" variant="outline" onClick={() => stopM.mutate()} className="h-7 gap-1.5 rounded-sm text-[11px] border-signal-alert/50 text-signal-alert"><Stop size={13} /> Arrêter</Button>
          ) : (
            <Button data-testid="gt-start-btn" size="sm" onClick={() => startM.mutate()} disabled={startM.isPending || !binaryPresent} className="h-7 gap-1.5 rounded-sm text-[11px]"><Play size={13} weight="fill" /> Démarrer le démon</Button>
          )}
          <button data-testid="gt-config-btn" onClick={() => setShowCfg((v) => !v)} className={`w-7 h-7 flex items-center justify-center rounded-sm border border-border hover:bg-white/5 transition-colors ${showCfg ? "text-primary" : "text-muted-foreground"}`}><Gear size={15} /></button>
        </div>
      </div>

      {showCfg && (
        <div className="px-4 py-3 border-b border-border bg-surface space-y-2" data-testid="gt-config">
          <div className="flex items-end gap-3 flex-wrap">
            <div className="w-64"><label className="text-[9px] uppercase tracking-wider text-muted-foreground">URL du démon GopherTrunk</label>
              <Input data-testid="gt-base-url" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} placeholder="http://localhost:8080" className="h-9 rounded-sm text-xs mono mt-0.5" /></div>
            <div className="w-72"><label className="text-[9px] uppercase tracking-wider text-muted-foreground">Fichier config.yaml (démarrage local)</label>
              <Input data-testid="gt-config-path" value={configPath} onChange={(e) => setConfigPath(e.target.value)} placeholder="/opt/gophertrunk/config.yaml" className="h-9 rounded-sm text-xs mono mt-0.5" /></div>
            <Button data-testid="gt-save" size="sm" onClick={() => saveM.mutate()} disabled={saveM.isPending} className="h-9 rounded-sm">Enregistrer</Button>
          </div>
          <p className="text-[10px] text-muted-foreground">Scanner radio numérique trunked (P25/DMR/TETRA/NXDN/Motorola/EDACS/LTR…) — binaire Go pur. Installez-le en local via <span className="mono">./install-gophertrunk.sh</span>, configurez vos systèmes dans <span className="mono">config.yaml</span>. Indisponible en cloud.</p>
          {st?.stderr_tail?.length > 0 && <pre className="text-[10px] mono text-signal-alert bg-background border border-border rounded-sm p-2 max-h-28 overflow-auto" data-testid="gt-stderr">{st.stderr_tail.join("\n")}</pre>}
        </div>
      )}

      {!reachable ? (
        <div className="flex-1 min-h-0">
          <EmptyState testid="gt-unavailable" icon={Broadcast} code="DÉMON HORS LIGNE"
            title="GopherTrunk indisponible"
            description={binaryPresent
              ? "Binaire présent — cliquez « Démarrer le démon » (nécessite une clé SDR et un config.yaml valide)."
              : "Scanner trunked P25/DMR/TETRA/NXDN local (binaire Go pur). Installez-le via ./install-gophertrunk.sh puis configurez vos systèmes. Indisponible en cloud."}
            action={<span className="mono text-[11px] text-muted-foreground">{st?.base_url}</span>} />
        </div>
      ) : (
        <div className="flex-1 flex min-h-0">
          <div className="flex-1 min-w-0 border-r border-border flex flex-col">
            <ScrollArea className="flex-1">
              <div className="p-4 space-y-4">
                <div className="flex gap-2 flex-wrap" data-testid="gt-stats">
                  <Stat label="Systèmes" value={systems.length} />
                  <Stat label="Appels" value={calls.length} />
                  <Stat label="Actifs" value={activeCalls.length} tone={activeCalls.length ? "text-signal-active" : "text-foreground"} />
                  <Stat label="Talkgroups" value={talkgroups.length} />
                </div>

                {systems.length > 0 && (
                  <div data-testid="gt-systems">
                    <div className="text-[10px] uppercase tracking-wider text-muted-foreground mb-1.5 flex items-center gap-1"><Stack size={12} /> Systèmes trunked</div>
                    <div className="space-y-1">
                      {systems.map((s, i) => (
                        <div key={i} className="border border-border rounded-sm px-2 py-1.5 bg-surface flex items-center gap-2 text-[11px] mono">
                          <span className="text-foreground font-semibold">{s.name || s.id || `Système ${i + 1}`}</span>
                          {s.protocol && <span className="text-primary">{s.protocol}</span>}
                          {(s.control_channel || s.cc) && <span className="text-muted-foreground">CC {s.control_channel || s.cc}</span>}
                          {(s.locked || s.cc_locked) && <span className="text-signal-active ml-auto">verrouillé</span>}
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {talkgroups.length > 0 && (
                  <div data-testid="gt-talkgroups">
                    <div className="text-[10px] uppercase tracking-wider text-muted-foreground mb-1.5 flex items-center gap-1"><UsersThree size={12} /> Talkgroups</div>
                    <div className="flex flex-wrap gap-1.5">
                      {talkgroups.slice(0, 60).map((tg, i) => (
                        <span key={i} className="mono text-[10px] px-1.5 py-0.5 rounded-sm border border-border bg-surface text-foreground">{tg.alias || tg.name || tg.id || String(tg)}</span>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </ScrollArea>
          </div>

          {/* Calls with audio */}
          <div className="w-96 shrink-0 flex flex-col">
            <div className="px-3 py-2 border-b border-border text-[10px] uppercase tracking-wider text-muted-foreground flex items-center gap-1.5"><SpeakerHigh size={13} /> Journal des appels ({calls.length})</div>
            <ScrollArea className="flex-1">
              <div className="p-3 space-y-2" data-testid="gt-calls">
                {calls.length === 0 ? (
                  <div className="text-[11px] text-muted-foreground text-center py-10">Aucun appel enregistré. Le démon suit le canal de contrôle et enregistre les appels vocaux.</div>
                ) : calls.map((c, i) => (
                  <div key={c.id || i} data-testid={`gt-call-${c.id || i}`} className="border border-border rounded-sm p-2 bg-surface space-y-1">
                    <div className="flex items-center gap-2 text-[11px] mono">
                      <span className="text-foreground font-semibold truncate max-w-[140px]">{c.talkgroup_alias || c.talkgroup || c.tg || "TG ?"}</span>
                      {c.protocol && <span className="text-primary">{c.protocol}</span>}
                      {(c.source || c.radio_id || c.src) && <span className="text-signal-active">RID {c.source || c.radio_id || c.src}</span>}
                      <span className="text-muted-foreground ml-auto">{c.freq_mhz || c.frequency || ""}</span>
                    </div>
                    {c.id != null && <audio controls preload="none" src={api.gophertrunkAudioUrl(c.id)} className="w-full h-8" data-testid={`gt-audio-${c.id || i}`} />}
                  </div>
                ))}
              </div>
            </ScrollArea>
          </div>
        </div>
      )}
    </div>
  );
}
