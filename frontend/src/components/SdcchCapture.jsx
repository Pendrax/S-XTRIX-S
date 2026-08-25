import React, { useState } from "react";
import { useQuery, useMutation } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { LockKey, Play, Stop } from "@phosphor-icons/react";
import { toast } from "sonner";

const PHASES = {
  idle: "inactif", starting: "démarrage", capturing: "enregistrement IQ",
  converting: "conversion cfile", done: "terminé", error: "erreur", cancelled: "annulé",
};

export const SdcchCapture = ({ sessionId }) => {
  const [arfcn, setArfcn] = useState("");
  const [seconds, setSeconds] = useState("20");
  const [mode, setMode] = useState("auto");

  const { data: si } = useQuery({ queryKey: ["capture-si"], queryFn: api.captureSi, refetchInterval: 3000 });
  const arfcnOptions = si?.arfcns || [];

  const { data: st } = useQuery({
    queryKey: ["sdcch", sessionId], queryFn: () => api.sdcchStatus(sessionId),
    enabled: !!sessionId, refetchInterval: 2000,
  });
  const startM = useMutation({
    mutationFn: () => api.sdcchStart(sessionId, {
      arfcn: Number(arfcn), seconds: Number(seconds), mode,
    }),
    onSuccess: () => toast.success("Capture SDCCH lancée — ne bougez pas l'antenne"),
    onError: (e) => toast.error(e?.response?.data?.detail || "Capture SDCCH impossible"),
  });
  const stopM = useMutation({ mutationFn: () => api.sdcchStop(sessionId) });

  const running = !!st?.running;
  const ready = st?.rtl_sdr && st?.grgsm_decode;
  const phase = PHASES[st?.phase] || st?.phase || "inactif";

  return (
    <div className="lg:col-span-2 border border-border bg-surface rounded-sm" data-testid="sdcch-capture">
      <div className="px-3 py-2 border-b border-border flex items-center gap-2">
        <LockKey size={15} className="text-signal-warning" />
        <span className="text-xs font-semibold uppercase tracking-wide">Capture SDCCH — chiffrement A5 réel</span>
        <span className="ml-auto text-[10px] mono" style={{ color: running ? "#F59E0B" : "#71717a" }}>
          {phase}{st?.progress != null && running ? ` · ${Math.round(st.progress * 100)}%` : ""}
        </span>
      </div>
      <div className="p-3 space-y-2">
        <p className="text-[11px] text-muted-foreground leading-relaxed">
          Enregistre le signal réel de l'ARFCN pendant N secondes (<span className="mono">rtl_sdr</span>),
          puis le décode en SDCCH (<span className="mono">grgsm_decode</span>) : les trames
          <b> Cipher Mode Command</b> révèlent l'algorithme <b>A5</b> réellement utilisé autour de vous.
          Signalisation uniquement — aucun contenu d'appel.
        </p>
        <div className="flex flex-wrap items-center gap-2">
          {arfcnOptions.length > 0 ? (
            <Select value={arfcn} onValueChange={setArfcn}>
              <SelectTrigger className="h-8 w-[150px] rounded-sm text-xs" data-testid="sdcch-arfcn-select">
                <SelectValue placeholder="ARFCN observé" />
              </SelectTrigger>
              <SelectContent>
                {arfcnOptions.map((a) => (
                  <SelectItem key={a.arfcn} value={String(a.arfcn)}>
                    {a.arfcn} · {a.plmn || "?"} {a.ccch_conf?.includes("combin") ? "(combiné)" : ""}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          ) : (
            <Input data-testid="sdcch-arfcn-input" value={arfcn} onChange={(e) => setArfcn(e.target.value)}
              placeholder="ARFCN" className="h-8 w-24 rounded-sm text-xs" />
          )}
          <Select value={seconds} onValueChange={setSeconds}>
            <SelectTrigger className="h-8 w-[110px] rounded-sm text-xs" data-testid="sdcch-seconds">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {["10", "20", "30", "60"].map((s) => <SelectItem key={s} value={s}>{s} s</SelectItem>)}
            </SelectContent>
          </Select>
          <Select value={mode} onValueChange={setMode}>
            <SelectTrigger className="h-8 w-[160px] rounded-sm text-xs" data-testid="sdcch-mode">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="auto">Auto (selon CCCH-CONF)</SelectItem>
              <SelectItem value="SDCCH8">SDCCH8 (TS1)</SelectItem>
              <SelectItem value="BCCH_SDCCH4">BCCH+SDCCH4 (TS0)</SelectItem>
            </SelectContent>
          </Select>
          {running ? (
            <Button data-testid="sdcch-stop-btn" size="sm" variant="outline"
              className="h-8 gap-1.5 rounded-sm border-signal-alert text-signal-alert"
              onClick={() => stopM.mutate()}>
              <Stop size={14} /> Arrêter
            </Button>
          ) : (
            <Button data-testid="sdcch-start-btn" size="sm" className="h-8 gap-1.5 rounded-sm"
              disabled={!arfcn || !ready || startM.isPending} onClick={() => startM.mutate()}>
              <Play size={14} /> Lancer la capture
            </Button>
          )}
          {!ready && (
            <span className="text-[10px] mono text-signal-alert">
              {!st?.rtl_sdr ? "rtl_sdr manquant" : "grgsm_decode manquant"}
            </span>
          )}
        </div>

        {(st?.ciphering || st?.cipher_frames > 0 || st?.error) && (
          <div className="text-[11px] mono px-2 py-1.5 rounded-sm border"
            data-testid="sdcch-result"
            style={{
              borderColor: st?.ciphering === "A5/0" ? "#EF444455" : "#3f3f46",
              color: st?.ciphering === "A5/0" ? "#EF4444" : "inherit",
            }}>
            {st?.error ? `Erreur : ${st.error}` : (
              <>{st.cipher_frames} trame(s) Cipher Mode · chiffrement : <b>{st.ciphering || "non observé"}</b>
                {st.ciphering === "A5/0" && " — TRAFIC EN CLAIR"}</>
            )}
          </div>
        )}

        {st?.log?.length > 0 && (
          <details className="border border-border/60 rounded-sm" data-testid="sdcch-log">
            <summary className="px-2 py-1 text-[10px] uppercase tracking-wide text-muted-foreground cursor-pointer hover:bg-white/5">
              Journal de la capture
            </summary>
            <pre className="mono text-[10px] text-muted-foreground whitespace-pre-wrap break-all px-2 py-1.5 bg-black/40 border-t border-border/60 max-h-44 overflow-auto">
              {st.log.join("\n")}
            </pre>
          </details>
        )}
      </div>
    </div>
  );
};
