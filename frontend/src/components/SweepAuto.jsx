import React, { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { ScrollArea } from "@/components/ui/scroll-area";
import { ArrowsClockwise, Play, Stop, LockKeyOpen } from "@phosphor-icons/react";
import { toast } from "sonner";

const BANDS = [
  { v: "GSM900", l: "GSM900 · ARFCN 1-124" },
  { v: "EGSM900", l: "E-GSM900 · 0-124 + 955-1023" },
  { v: "DCS1800", l: "DCS1800 · 512-885" },
  { v: "GSM850", l: "GSM850 · 128-251" },
];

const fmtEta = (s) => (s >= 3600 ? `${Math.round(s / 360) / 10} h` : s >= 60 ? `${Math.round(s / 60)} min` : `${s} s`);

export const SweepAuto = ({ sessionId }) => {
  const qc = useQueryClient();
  const [source, setSource] = useState("auto");
  const [band, setBand] = useState("GSM900");
  const [seed, setSeed] = useState("");
  const [dwell, setDwell] = useState("20");
  const [mode, setMode] = useState("loop");
  const [skipSilent, setSkipSilent] = useState(true);
  const [sdcchAuto, setSdcchAuto] = useState(true);

  const { data: st } = useQuery({
    queryKey: ["sweep", sessionId], queryFn: () => api.sweepStatus(sessionId),
    enabled: !!sessionId, refetchInterval: 1500,
  });

  const startM = useMutation({
    mutationFn: () => api.sweepStart(sessionId, {
      source, band: source === "band" ? band : undefined,
      arfcns: seed.split(/[^0-9]+/).filter(Boolean).map(Number),
      dwell_s: Number(dwell), mode, skip_silent: skipSilent, sdcch_auto: sdcchAuto,
    }),
    onSuccess: (s) => { toast.success(`Balayage lancé · ${s.queue_len} ARFCN en file`); qc.invalidateQueries({ queryKey: ["sweep", sessionId] }); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Balayage impossible"),
  });
  const stopM = useMutation({
    mutationFn: () => api.sweepStop(sessionId),
    onSuccess: () => { toast.info("Balayage arrêté"); qc.invalidateQueries({ queryKey: ["sweep", sessionId] }); },
  });

  const running = !!st?.running;
  const cur = st?.current;
  const results = st?.results || [];
  const progress = cur?.dwell_s ? Math.min(100, Math.round((cur.elapsed_s / cur.dwell_s) * 100)) : 0;

  return (
    <div className="lg:col-span-2 border border-border bg-surface rounded-sm" data-testid="sweep-auto">
      <div className="px-3 py-2 border-b border-border flex items-center gap-2 flex-wrap">
        <ArrowsClockwise size={15} className={running ? "text-signal-active animate-spin" : "text-muted-foreground"} />
        <span className="text-xs font-semibold uppercase tracking-wide">Balayage automatique des ARFCN</span>
        {running && (
          <span data-testid="sweep-badge" className="text-[10px] mono px-1.5 py-0.5 rounded-sm border border-signal-active/40 text-signal-active">
            EN COURS · tour {st.cycles + 1}
          </span>
        )}
        <span className="ml-auto text-[10px] mono text-muted-foreground">
          {st?.queue_len || 0} en file · {st?.found || 0} actifs · {st?.visits || 0} visites
          {running && st?.eta_s ? ` · reste ~${fmtEta(st.eta_s)}` : ""}
        </span>
      </div>

      <div className="p-3 space-y-2.5">
        <p className="text-[11px] text-muted-foreground leading-relaxed">
          <span className="mono">grgsm_livemon</span> ne démodule qu'un canal à la fois : le balayage
          l'enchaîne d'un ARFCN à l'autre et note ce qui a été capté (cellule, voisins, chiffrement).
          En mode <b>auto</b>, la file se construit sur du <b>réel</b> — canaux déjà observés
          <span className="text-foreground/70"> + voisins décodés dans les SI2</span> — et s'étend de proche
          en proche à chaque découverte.
        </p>

        <div className="flex flex-wrap items-center gap-2">
          <Select value={source} onValueChange={setSource} disabled={running}>
            <SelectTrigger className="h-8 w-[210px] rounded-sm text-xs" data-testid="sweep-source">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="auto">Auto · observés + voisins</SelectItem>
              <SelectItem value="band">Bande complète</SelectItem>
              <SelectItem value="manual">Liste manuelle</SelectItem>
            </SelectContent>
          </Select>

          {source === "band" ? (
            <Select value={band} onValueChange={setBand} disabled={running}>
              <SelectTrigger className="h-8 w-[220px] rounded-sm text-xs" data-testid="sweep-band">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {BANDS.map((b) => <SelectItem key={b.v} value={b.v}>{b.l}</SelectItem>)}
              </SelectContent>
            </Select>
          ) : (
            <Input data-testid="sweep-arfcns" value={seed} onChange={(e) => setSeed(e.target.value)}
              disabled={running} className="h-8 w-[190px] rounded-sm text-xs mono"
              placeholder={source === "manual" ? "44, 62, 75" : "ARFCN d'amorce (option.)"} />
          )}

          <Select value={dwell} onValueChange={setDwell} disabled={running}>
            <SelectTrigger className="h-8 w-[120px] rounded-sm text-xs" data-testid="sweep-dwell">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {["10", "20", "30", "60", "120"].map((s) => <SelectItem key={s} value={s}>{s} s / canal</SelectItem>)}
            </SelectContent>
          </Select>

          <Select value={mode} onValueChange={setMode} disabled={running}>
            <SelectTrigger className="h-8 w-[150px] rounded-sm text-xs" data-testid="sweep-mode">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="loop">Boucle continue</SelectItem>
              <SelectItem value="once">Un seul passage</SelectItem>
            </SelectContent>
          </Select>

          {running ? (
            <Button data-testid="sweep-stop-btn" size="sm" variant="outline"
              className="h-8 gap-1.5 rounded-sm border-signal-alert text-signal-alert"
              onClick={() => stopM.mutate()} disabled={stopM.isPending}>
              <Stop size={14} /> Arrêter
            </Button>
          ) : (
            <Button data-testid="sweep-start-btn" size="sm" className="h-8 gap-1.5 rounded-sm"
              onClick={() => startM.mutate()} disabled={startM.isPending || !st?.livemon_available}>
              <Play size={14} /> Lancer le balayage
            </Button>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-4">
          <label className="flex items-center gap-2 text-[11px] text-muted-foreground cursor-pointer">
            <Switch checked={skipSilent} onCheckedChange={setSkipSilent} disabled={running} data-testid="sweep-skip-silent" />
            Sauter un canal muet après 8 s
          </label>
          <label className="flex items-center gap-2 text-[11px] text-muted-foreground cursor-pointer">
            <Switch checked={sdcchAuto} onCheckedChange={setSdcchAuto} disabled={running} data-testid="sweep-sdcch-auto" />
            <LockKeyOpen size={13} className="text-signal-warning" />
            Capture SDCCH (A5) sur le canal le plus fort à chaque tour
          </label>
        </div>

        {!st?.livemon_available && (
          <div className="text-[11px] text-signal-alert bg-signal-alert/10 border border-signal-alert/30 rounded-sm px-2 py-1.5" data-testid="sweep-unavailable">
            grgsm_livemon introuvable — le balayage nécessite gr-gsm + un RTL-SDR en local.
          </div>
        )}

        {cur && (
          <div className="border border-border/60 rounded-sm px-2 py-1.5" data-testid="sweep-current">
            <div className="flex items-center gap-2 text-[11px] mono">
              <span className="text-signal-active">ARFCN {cur.arfcn}</span>
              <span className="text-muted-foreground">{cur.freq_mhz} MHz</span>
              <span className={cur.frames ? "text-signal-trusted" : "text-muted-foreground"}>
                {cur.frames} trame(s)
              </span>
              <span className="ml-auto text-muted-foreground">
                {cur.elapsed_s}s / {cur.dwell_s}s · {(st?.index ?? 0) + 1}/{st?.queue_len}
              </span>
            </div>
            <div className="mt-1 h-1 bg-surface-elevated rounded-sm overflow-hidden">
              <div className="h-full bg-signal-active transition-all duration-500" style={{ width: `${progress}%` }} />
            </div>
          </div>
        )}

        {st?.last_sdcch && (
          <div className="text-[11px] mono px-2 py-1.5 rounded-sm border" data-testid="sweep-sdcch-result"
            style={{
              borderColor: st.last_sdcch.ciphering === "A5/0" ? "#EF444455" : "#3f3f46",
              color: st.last_sdcch.ciphering === "A5/0" ? "#EF4444" : "inherit",
            }}>
            SDCCH auto · ARFCN {st.last_sdcch.arfcn} : chiffrement <b>{st.last_sdcch.ciphering || "non observé"}</b>
            {st.last_sdcch.cipher_frames ? ` · ${st.last_sdcch.cipher_frames} trame(s) Cipher Mode` : ""}
            {st.last_sdcch.error ? ` · ${st.last_sdcch.error}` : ""}
          </div>
        )}

        {st?.error && (
          <div className="text-[11px] mono text-signal-alert" data-testid="sweep-error">{st.error}</div>
        )}

        {results.length > 0 && (
          <div className="border border-border/60 rounded-sm" data-testid="sweep-results">
            <div className="grid grid-cols-[58px_74px_60px_1fr_60px_66px_58px] gap-2 px-2 py-1 text-[10px] uppercase tracking-wide text-muted-foreground border-b border-border/60">
              <span>ARFCN</span><span>MHz</span><span>Trames</span><span>PLMN / CID</span><span>Voisins</span><span>A5</span><span>dBm</span>
            </div>
            <ScrollArea className="max-h-[220px]">
              <div className="divide-y divide-border/40">
                {results.map((r) => (
                  <div key={r.arfcn} data-testid={`sweep-row-${r.arfcn}`}
                    className="grid grid-cols-[58px_74px_60px_1fr_60px_66px_58px] gap-2 px-2 py-1 text-[10px] mono hover:bg-white/5">
                    <span className={r.frames ? "text-signal-active" : "text-muted-foreground"}>{r.arfcn}</span>
                    <span className="text-muted-foreground">{r.freq_mhz}</span>
                    <span className={r.frames ? "text-signal-trusted" : "text-muted-foreground"}>{r.frames}</span>
                    <span className="truncate">{r.plmn ? `${r.plmn}${r.cid != null ? " / " + r.cid : ""}` : "—"}</span>
                    <span className="text-muted-foreground">{r.neighbours?.length || 0}</span>
                    <span style={{ color: r.ciphering === "A5/0" ? "#EF4444" : undefined }}>{r.ciphering || "—"}</span>
                    <span className="text-muted-foreground">{r.max_dbm != null ? r.max_dbm : "—"}</span>
                  </div>
                ))}
              </div>
            </ScrollArea>
          </div>
        )}

        {st?.log?.length > 0 && (
          <details className="border border-border/60 rounded-sm" data-testid="sweep-log">
            <summary className="px-2 py-1 text-[10px] uppercase tracking-wide text-muted-foreground cursor-pointer hover:bg-white/5">
              Journal du balayage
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
