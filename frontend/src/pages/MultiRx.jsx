import React, { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { arfcnToFreq, arfcnBand } from "@/lib/gsm";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Broadcast, Plus, Trash, Play, Stop, Stack } from "@phosphor-icons/react";
import { toast } from "sonner";

export default function MultiRx() {
  const qc = useQueryClient();
  const [mode, setMode] = useState("dongles");
  const [channels, setChannels] = useState([{ id: crypto.randomUUID(), device: "0", arfcn: "44" }, { id: crypto.randomUUID(), device: "1", arfcn: "62" }]);
  const [wbDevice, setWbDevice] = useState("0");
  const [wbArfcns, setWbArfcns] = useState("44, 46, 48");
  const [sampRate, setSampRate] = useState("2000000");
  const [gain, setGain] = useState("");

  const { data: st } = useQuery({ queryKey: ["multirx"], queryFn: api.multirxStatus, refetchInterval: 1500 });

  const startM = useMutation({
    mutationFn: () => api.multirxStart(mode === "dongles"
      ? { mode, gain: gain.trim() || undefined, channels: channels.filter((c) => c.arfcn).map((c) => ({ device: c.device, arfcn: Number(c.arfcn) })) }
      : { mode, gain: gain.trim() || undefined, device: wbDevice, samp_rate: Number(sampRate), arfcns: wbArfcns.split(/[^0-9]+/).filter(Boolean).map(Number) }),
    onSuccess: () => { toast.success("Multi-récepteur démarré"); qc.invalidateQueries({ queryKey: ["multirx"] }); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Démarrage impossible"),
  });
  const stopM = useMutation({ mutationFn: api.multirxStop, onSuccess: () => { toast.info("Arrêté"); qc.invalidateQueries({ queryKey: ["multirx"] }); } });

  const running = !!st?.running;
  const setCh = (i, k, v) => setChannels((cs) => cs.map((c, j) => (j === i ? { ...c, [k]: v } : c)));

  return (
    <div className="flex flex-col h-full min-h-0" data-testid="multirx-page">
      <div className="px-4 py-2.5 border-b border-border flex items-center gap-3 flex-wrap">
        <Stack size={16} className="text-primary" />
        <span className="text-sm font-semibold">Multi-Récepteur</span>
        <span className={`text-[10px] mono px-1.5 py-0.5 rounded-sm border ${running
          ? "border-signal-active/40 text-signal-active" : "border-border text-muted-foreground"}`}>
          {running ? "EN COURS" : "ARRÊTÉ"}
        </span>
        {st && !st.livemon && (
          <span className="text-[10px] mono text-signal-alert" data-testid="multirx-unavailable">
            grgsm_livemon introuvable — disponible en local (RTL-SDR)
          </span>
        )}
      </div>

      <ScrollArea className="flex-1">
        <div className="p-4 space-y-4 max-w-3xl">
          <p className="text-[11px] text-muted-foreground leading-snug">
            Surveille <span className="font-semibold">plusieurs ARFCN en parallèle</span> et alimente les cellules / paging / chiffrement en temps réel.
            Inspiré de GR-MultipleReceivers.
          </p>

          {/* Mode */}
          <div className="flex gap-2" data-testid="multirx-mode">
            {[["dongles", "Plusieurs clés (1 clé = 1 ARFCN)"], ["wideband", "Large bande (1 clé channelisée, exp.)"]].map(([m, label]) => (
              <button key={m} data-testid={`multirx-mode-${m}`} disabled={running}
                onClick={() => setMode(m)}
                className={`flex-1 h-9 rounded-sm text-xs border transition-colors ${m === mode
                  ? "border-primary bg-primary/15 text-primary" : "border-border text-muted-foreground hover:bg-white/5"}`}>
                {label}
              </button>
            ))}
          </div>

          {mode === "dongles" ? (
            <div className="border border-border rounded-sm p-3 space-y-2" data-testid="multirx-dongles">
              <div className="text-[10px] uppercase tracking-wider text-muted-foreground">Canaux (une clé RTL-SDR par ligne)</div>
              {channels.map((c, i) => {
                const f = arfcnToFreq(c.arfcn);
                return (
                  <div key={c.id} className="flex items-center gap-2" data-testid={`multirx-ch-${i}`}>
                    <div className="w-28">
                      <Input value={c.device} disabled={running} onChange={(e) => setCh(i, "device", e.target.value)}
                        placeholder="rtl=0 / série" className="h-8 rounded-sm text-xs mono" data-testid={`multirx-device-${i}`} />
                    </div>
                    <div className="w-24">
                      <Input value={c.arfcn} disabled={running} onChange={(e) => setCh(i, "arfcn", e.target.value)}
                        placeholder="ARFCN" className="h-8 rounded-sm text-xs mono" data-testid={`multirx-arfcn-${i}`} />
                    </div>
                    <span className="mono text-[10px] text-muted-foreground flex-1">
                      {f ? `${f} MHz · ${arfcnBand(c.arfcn)}` : (c.arfcn ? "hors plage" : "")}
                    </span>
                    <button disabled={running || channels.length <= 1} onClick={() => setChannels((cs) => cs.filter((_, j) => j !== i))}
                      className="text-muted-foreground hover:text-signal-alert disabled:opacity-30" data-testid={`multirx-del-${i}`}>
                      <Trash size={14} />
                    </button>
                  </div>
                );
              })}
              <Button size="sm" variant="outline" disabled={running} onClick={() => setChannels((cs) => [...cs, { id: crypto.randomUUID(), device: String(cs.length), arfcn: "" }])}
                className="h-7 gap-1.5 rounded-sm text-[11px]" data-testid="multirx-add">
                <Plus size={13} /> Ajouter un canal
              </Button>
            </div>
          ) : (
            <div className="border border-border rounded-sm p-3 space-y-3" data-testid="multirx-wideband">
              <div className="flex gap-3">
                <div className="w-28">
                  <label className="text-[9px] uppercase tracking-wider text-muted-foreground">Clé (device)</label>
                  <Input value={wbDevice} disabled={running} onChange={(e) => setWbDevice(e.target.value)} className="h-8 rounded-sm text-xs mono mt-0.5" data-testid="multirx-wb-device" />
                </div>
                <div className="w-36">
                  <label className="text-[9px] uppercase tracking-wider text-muted-foreground">Samp. rate</label>
                  <Input value={sampRate} disabled={running} onChange={(e) => setSampRate(e.target.value)} className="h-8 rounded-sm text-xs mono mt-0.5" data-testid="multirx-wb-samprate" />
                </div>
                <div className="flex-1">
                  <label className="text-[9px] uppercase tracking-wider text-muted-foreground">ARFCN (séparés par virgule)</label>
                  <Input value={wbArfcns} disabled={running} onChange={(e) => setWbArfcns(e.target.value)} className="h-8 rounded-sm text-xs mono mt-0.5" data-testid="multirx-wb-arfcns" />
                </div>
              </div>
              <p className="text-[10px] text-signal-warning">Expérimental · CPU intensif. Les ARFCN doivent tenir dans la bande passante (samp_rate).</p>
            </div>
          )}

          <div className="flex items-end gap-3">
            <div className="w-24">
              <label className="text-[9px] uppercase tracking-wider text-muted-foreground">Gain</label>
              <Input value={gain} disabled={running} onChange={(e) => setGain(e.target.value)} placeholder="auto" className="h-8 rounded-sm text-xs mono mt-0.5" data-testid="multirx-gain" />
            </div>
            {running ? (
              <Button data-testid="multirx-stop" variant="outline" onClick={() => stopM.mutate()}
                className="h-9 gap-1.5 rounded-sm border-signal-alert text-signal-alert"><Stop size={15} /> Arrêter</Button>
            ) : (
              <Button data-testid="multirx-start" onClick={() => startM.mutate()} disabled={startM.isPending || (st && !st.livemon)}
                className="h-9 gap-1.5 rounded-sm"><Play size={15} weight="fill" /> Démarrer</Button>
            )}
          </div>

          {/* Channel status */}
          {st?.channels?.length > 0 && (
            <div className="space-y-2" data-testid="multirx-status">
              <div className="text-[10px] uppercase tracking-wider text-muted-foreground">Récepteurs</div>
              {st.channels.map((c, i) => (
                <div key={i} className="border border-border rounded-sm p-2 space-y-1" data-testid={`multirx-rx-${i}`}>
                  <div className="flex items-center gap-2">
                    <span className={`w-2 h-2 rounded-full ${c.alive ? "bg-signal-active animate-pulse" : "bg-signal-alert"}`} />
                    <span className="mono text-[11px]">ARFCN {Array.isArray(c.arfcn) ? c.arfcn.join(", ") : c.arfcn}</span>
                    <span className="mono text-[10px] text-muted-foreground">{c.freq_mhz} MHz · dev {c.device} · pid {c.pid}</span>
                  </div>
                  {c.log?.length > 0 && (
                    <pre className="mono text-[9px] text-muted-foreground whitespace-pre-wrap break-all max-h-16 overflow-auto">{c.log.slice(-4).join("\n")}</pre>
                  )}
                </div>
              ))}
            </div>
          )}
          {st?.error && <div className="text-[11px] text-signal-alert" data-testid="multirx-error">{st.error}</div>}
        </div>
      </ScrollArea>
    </div>
  );
}
