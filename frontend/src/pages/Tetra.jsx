import React, { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Radio, Play, Stop, UsersThree, ChatText, LockKey, LockKeyOpen, SpeakerHigh, WarningCircle } from "@phosphor-icons/react";
import { toast } from "sonner";

function Stat({ label, value, tone }) {
  return (
    <div className="border border-border rounded-sm px-3 py-2 bg-surface min-w-[92px]">
      <div className="text-[9px] uppercase tracking-wider text-muted-foreground">{label}</div>
      <div className={`mono text-lg font-bold ${tone || "text-foreground"}`}>{value}</div>
    </div>
  );
}

export default function Tetra() {
  const qc = useQueryClient();
  const [freq, setFreq] = useState("936.4");
  const [device, setDevice] = useState("0");
  const [gain, setGain] = useState("");

  const { data: st } = useQuery({ queryKey: ["tetra"], queryFn: api.tetraStatus, refetchInterval: 2000 });
  const { data: voicesData } = useQuery({ queryKey: ["tetra-voices"], queryFn: api.tetraVoices, refetchInterval: 5000 });

  const startM = useMutation({
    mutationFn: () => api.tetraStart({ freq_mhz: Number(freq), device, gain: gain.trim() || undefined }),
    onSuccess: () => { toast.success("TETRA démarré"); qc.invalidateQueries({ queryKey: ["tetra"] }); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Démarrage impossible"),
  });
  const stopM = useMutation({
    mutationFn: api.tetraStop,
    onSuccess: () => { toast.info("TETRA arrêté"); qc.invalidateQueries({ queryKey: ["tetra"] }); qc.invalidateQueries({ queryKey: ["tetra-voices"] }); },
  });

  const running = !!st?.running;
  const installed = !!st?.installed;
  const events = st?.events || [];
  const sds = st?.sds || [];
  const talkgroups = st?.talkgroups || [];
  const voices = voicesData?.files || [];

  return (
    <div className="flex flex-col h-full min-h-0" data-testid="tetra-page">
      <div className="px-4 py-2.5 border-b border-border flex items-center gap-3 flex-wrap">
        <Radio size={16} className="text-primary" />
        <span className="text-sm font-semibold">Décodeur TETRA</span>
        <span className={`text-[10px] mono px-1.5 py-0.5 rounded-sm border ${running
          ? "border-signal-active/40 text-signal-active" : "border-border text-muted-foreground"}`} data-testid="tetra-state">
          {running ? "EN COURS" : "ARRÊTÉ"}
        </span>
        {st && !installed && (
          <span className="text-[10px] mono text-signal-alert flex items-center gap-1" data-testid="tetra-unavailable">
            <WarningCircle size={12} /> tetra-kit introuvable — build local requis (voir ./install-tetra.sh)
          </span>
        )}
      </div>

      <div className="flex-1 flex min-h-0">
        {/* ---- Left: controls + events ---- */}
        <div className="flex-1 min-w-0 border-r border-border flex flex-col">
          <ScrollArea className="flex-1">
            <div className="p-4 space-y-4 max-w-3xl">
              <p className="text-[11px] text-muted-foreground leading-snug">
                Réception <span className="font-semibold">TETRA downlink</span> via la chaîne open-source{" "}
                <span className="mono">tetra-kit</span> : <span className="mono">phy (π/4-DQPSK)</span> →{" "}
                <span className="mono">decoder</span> → <span className="mono">recorder</span> (UDP 42000/42100).
                Voix, SDS, talkgroups et chiffrement en temps réel. Nécessite la clé RTL-SDR + tetra-kit compilé
                localement — indisponible en cloud.
              </p>

              {/* Controls */}
              <div className="flex items-end gap-3 flex-wrap" data-testid="tetra-controls">
                <div className="w-32">
                  <label className="text-[9px] uppercase tracking-wider text-muted-foreground">Fréquence (MHz)</label>
                  <Input value={freq} disabled={running} onChange={(e) => setFreq(e.target.value)}
                    className="h-9 rounded-sm text-sm mono mt-0.5" data-testid="tetra-freq" />
                </div>
                <div className="w-24">
                  <label className="text-[9px] uppercase tracking-wider text-muted-foreground">Clé (device)</label>
                  <Input value={device} disabled={running} onChange={(e) => setDevice(e.target.value)}
                    className="h-9 rounded-sm text-sm mono mt-0.5" data-testid="tetra-device" />
                </div>
                <div className="w-20">
                  <label className="text-[9px] uppercase tracking-wider text-muted-foreground">Gain</label>
                  <Input value={gain} disabled={running} onChange={(e) => setGain(e.target.value)} placeholder="auto"
                    className="h-9 rounded-sm text-sm mono mt-0.5" data-testid="tetra-gain" />
                </div>
                {running ? (
                  <Button data-testid="tetra-stop-btn" variant="outline" onClick={() => stopM.mutate()}
                    className="h-9 gap-1.5 rounded-sm border-signal-alert text-signal-alert"><Stop size={15} /> Arrêter</Button>
                ) : (
                  <Button data-testid="tetra-start-btn" onClick={() => startM.mutate()}
                    disabled={startM.isPending || !installed}
                    className="h-9 gap-1.5 rounded-sm"><Play size={15} weight="fill" /> Démarrer</Button>
                )}
              </div>

              {/* Stats */}
              <div className="flex gap-2 flex-wrap" data-testid="tetra-stats">
                <Stat label="Trames" value={st?.frames ?? 0} />
                <Stat label="SSI" value={st?.ssi_count ?? 0} />
                <Stat label="Talkgroups" value={talkgroups.length} />
                <Stat label="Chiffrées" value={st?.encrypted_frames ?? 0}
                  tone={(st?.encrypted_frames || 0) > 0 ? "text-signal-warning" : "text-foreground"} />
                <Stat label="Voix" value={voices.length} tone="text-signal-active" />
              </div>

              {/* Encryption indicator */}
              <div className="flex items-center gap-2 text-[11px] mono" data-testid="tetra-cipher">
                {(st?.encrypted_frames || 0) > 0 ? (
                  <><LockKey size={13} className="text-signal-warning" /><span className="text-signal-warning">Trafic chiffré détecté ({st.encrypted_frames} trames)</span></>
                ) : (
                  <><LockKeyOpen size={13} className="text-muted-foreground" /><span className="text-muted-foreground">Aucune trame chiffrée observée</span></>
                )}
              </div>

              {/* Talkgroups */}
              {talkgroups.length > 0 && (
                <div data-testid="tetra-talkgroups">
                  <div className="text-[10px] uppercase tracking-wider text-muted-foreground mb-1.5 flex items-center gap-1">
                    <UsersThree size={12} /> Talkgroups (GSSI)
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {talkgroups.map((tg) => (
                      <span key={tg} data-testid={`tetra-tg-${tg}`}
                        className="mono text-[10px] px-1.5 py-0.5 rounded-sm border border-border bg-surface text-foreground">{tg}</span>
                    ))}
                  </div>
                </div>
              )}

              {/* SDS messages */}
              {sds.length > 0 && (
                <div data-testid="tetra-sds">
                  <div className="text-[10px] uppercase tracking-wider text-muted-foreground mb-1.5 flex items-center gap-1">
                    <ChatText size={12} /> Messages SDS ({sds.length})
                  </div>
                  <div className="space-y-1">
                    {sds.slice().reverse().slice(0, 30).map((m, i) => (
                      <div key={i} data-testid={`tetra-sds-${i}`} className="border border-border rounded-sm px-2 py-1 bg-surface flex items-start gap-2">
                        <span className="mono text-[9px] text-muted-foreground shrink-0">{m.ssi ?? "—"}</span>
                        <span className="mono text-[11px] text-foreground break-all">{m.text}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {st?.error && <div className="text-[11px] text-signal-alert" data-testid="tetra-error">{st.error}</div>}
            </div>
          </ScrollArea>

          {/* Live event feed */}
          <div className="border-t border-border h-52 shrink-0 flex flex-col">
            <div className="px-3 py-1.5 border-b border-border text-[10px] uppercase tracking-wider text-muted-foreground flex items-center gap-2">
              <span className={`w-1.5 h-1.5 rounded-full ${running ? "bg-signal-active animate-pulse" : "bg-muted-foreground"}`} />
              Flux d'événements TETRA
            </div>
            <ScrollArea className="flex-1">
              <div className="p-2 space-y-0.5" data-testid="tetra-events">
                {events.length === 0 ? (
                  <div className="text-[11px] text-muted-foreground p-3 text-center">
                    {running ? "En attente de trames décodées…" : "Démarrez le décodeur pour voir le flux."}
                  </div>
                ) : (
                  events.slice().reverse().map((ev, i) => (
                    <div key={i} data-testid={`tetra-ev-${i}`} className="mono text-[10px] flex items-center gap-2 px-1">
                      <span className="text-muted-foreground shrink-0">
                        {ev.ts ? new Date(ev.ts * 1000).toLocaleTimeString() : ""}
                      </span>
                      <span className="text-primary shrink-0">{ev.label}</span>
                      {ev.ssi != null && <span className="text-muted-foreground">SSI {ev.ssi}</span>}
                      {ev.gssi != null && <span className="text-signal-active">GSSI {ev.gssi}</span>}
                    </div>
                  ))
                )}
              </div>
            </ScrollArea>
          </div>
        </div>

        {/* ---- Right: decoded voices ---- */}
        <div className="w-80 shrink-0 flex flex-col">
          <div className="px-3 py-2 border-b border-border text-[10px] uppercase tracking-wider text-muted-foreground flex items-center gap-1.5">
            <SpeakerHigh size={13} /> Voix décodées ({voices.length})
          </div>
          <ScrollArea className="flex-1">
            <div className="p-3 space-y-2" data-testid="tetra-voices">
              {voices.length === 0 ? (
                <div className="text-[11px] text-muted-foreground text-center py-10" data-testid="tetra-voices-empty">
                  <SpeakerHigh size={26} className="mx-auto mb-2 opacity-40" />
                  Aucune voix enregistrée.<br />Les fichiers WAV du recorder apparaissent ici.
                </div>
              ) : (
                voices.map((v) => (
                  <div key={v.name} data-testid={`tetra-voice-${v.name}`} className="border border-border rounded-sm p-2 bg-surface space-y-1">
                    <div className="mono text-[10px] text-foreground break-all">{v.name}</div>
                    <div className="mono text-[9px] text-muted-foreground">
                      {(v.size / 1024).toFixed(0)} Ko · {v.mtime ? new Date(v.mtime * 1000).toLocaleTimeString() : ""}
                    </div>
                    <audio controls preload="none" src={api.tetraVoiceUrl(v.name)}
                      className="w-full h-8" data-testid={`tetra-audio-${v.name}`} />
                  </div>
                ))
              )}
            </div>
          </ScrollArea>
        </div>
      </div>
    </div>
  );
}
