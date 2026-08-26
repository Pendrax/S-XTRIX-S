import React, { useState, useRef, useEffect } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useSession } from "@/context/SessionContext";
import { EmptyState } from "@/components/common";
import { fmtBytes } from "@/lib/format";
import { freqToArfcn, arfcnToFreq, arfcnBand } from "@/lib/gsm";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { ScrollArea } from "@/components/ui/scroll-area";
import { UploadSimple, Play, Stop, Trash, ArrowsClockwise, FileAudio, DownloadSimple, LockKey, Waveform, RadioButton, SpeakerHigh } from "@phosphor-icons/react";
import { toast } from "sonner";

const CHUNK = 4 * 1024 * 1024;
const KIND_LABEL = { cfile: "cfile", bursts: "bursts", raw: "I/Q brut" };
const DURATIONS = [10, 20, 30, 60];

function CfileCapture({ onDone }) {
  const [arfcn, setArfcn] = useState("");
  const [freq, setFreq] = useState("");
  const [seconds, setSeconds] = useState("20");
  const [sampRate, setSampRate] = useState("1000000");
  const [gain, setGain] = useState("");
  const [name, setName] = useState("");
  const [autoDecode, setAutoDecode] = useState(false);
  const lastDone = useRef(null);

  const { data: st } = useQuery({
    queryKey: ["capture-status"], queryFn: api.captureStatus, refetchInterval: 1000,
  });

  const startM = useMutation({
    mutationFn: () => api.captureStart({
      arfcn: arfcn === "" ? undefined : Number(arfcn),
      freq_mhz: arfcn === "" && freq !== "" ? parseFloat(freq.replace(",", ".")) : undefined,
      seconds: Number(seconds) || 20,
      samp_rate: Number(sampRate) || 1000000,
      gain: gain.trim() || undefined,
      name: name.trim() || undefined,
    }),
    onSuccess: () => { lastDone.current = null; toast.success("Enregistrement lancé"); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Enregistrement impossible"),
  });
  const stopM = useMutation({ mutationFn: api.captureStop, onSuccess: () => toast.info("Enregistrement arrêté") });

  useEffect(() => {
    if (st?.phase === "done" && st.filename && lastDone.current !== st.filename) {
      lastDone.current = st.filename;
      toast.success(`Capture enregistrée : ${st.filename}`);
      onDone?.(st.filename, autoDecode);
    }
  }, [st?.phase, st?.filename]); // eslint-disable-line react-hooks/exhaustive-deps

  const running = !!st?.running;
  const rtlOk = st?.rtl_sdr;
  const freqHit = freq.trim() && !arfcn ? freqToArfcn(freq.replace(",", ".")) : null;
  const rate = Number(sampRate) || 1000000;
  const secs = Math.max(5, Math.min(120, Number(seconds) || 0));
  const estMb = Math.round((rate * secs * 8) / 1e6);

  return (
    <div className="p-3 border-b border-border space-y-2" data-testid="cfile-capture">
      <div className="flex items-center gap-1.5">
        <RadioButton size={13} className="text-signal-alert" />
        <span className="text-[10px] font-semibold uppercase tracking-wide flex-1">Enregistrer une capture (.cfile)</span>
      </div>
      {st && !st.rtl_sdr && (
        <p className="text-[10px] mono text-signal-alert" data-testid="capture-unavailable">
          rtl_sdr introuvable — disponible en local (RTL-SDR)
        </p>
      )}
      <div className="flex gap-2">
        <div className="flex-1">
          <label className="text-[9px] uppercase tracking-wider text-muted-foreground">ARFCN</label>
          <Input data-testid="capture-arfcn" value={arfcn} disabled={running}
            onChange={(e) => { setArfcn(e.target.value); if (e.target.value) setFreq(""); }}
            placeholder="44" className="h-7 rounded-sm text-xs mono mt-0.5" />
        </div>
        <div className="flex-1">
          <label className="text-[9px] uppercase tracking-wider text-muted-foreground">ou MHz</label>
          <Input data-testid="capture-freq" value={freq} disabled={running}
            onChange={(e) => { setFreq(e.target.value); if (e.target.value) setArfcn(""); }}
            placeholder="943.8" className="h-7 rounded-sm text-xs mono mt-0.5" />
        </div>
      </div>
      <div className="mono text-[9px] min-h-[12px]" data-testid="capture-freq-hint">
        {arfcn.trim() ? (
          arfcnToFreq(arfcn)
            ? <span className="text-muted-foreground">ARFCN {parseInt(arfcn)} ↔ {arfcnToFreq(arfcn)} MHz · {arfcnBand(arfcn)}</span>
            : <span className="text-signal-warning">ARFCN {arfcn} hors plage GSM</span>
        ) : freqHit ? (
          <span className="text-signal-active">{parseFloat(freq)} MHz ↔ ARFCN {freqHit.arfcn} · {freqHit.band}</span>
        ) : freq.trim() ? (
          <span className="text-muted-foreground">fréquence libre : capturée telle quelle</span>
        ) : <span className="text-muted-foreground">ARFCN ou fréquence à enregistrer</span>}
      </div>
      <div>
        <label className="text-[9px] uppercase tracking-wider text-muted-foreground">Durée (s)</label>
        <div className="flex gap-1 mt-0.5">
          {DURATIONS.map((d) => (
            <button key={d} data-testid={`capture-dur-${d}`} disabled={running}
              onClick={() => setSeconds(String(d))}
              className={`flex-1 h-7 rounded-sm text-[11px] mono border transition-colors ${String(d) === seconds
                ? "border-primary bg-primary/15 text-primary" : "border-border text-muted-foreground hover:bg-white/5"}`}>
              {d}
            </button>
          ))}
          <Input data-testid="capture-seconds" value={seconds} disabled={running}
            onChange={(e) => setSeconds(e.target.value)}
            className="h-7 w-14 rounded-sm text-xs mono" placeholder="≤120" />
        </div>
      </div>
      <div className="flex gap-2">
        <div className="flex-1">
          <label className="text-[9px] uppercase tracking-wider text-muted-foreground">Samp. rate</label>
          <Input data-testid="capture-samprate" value={sampRate} disabled={running}
            onChange={(e) => setSampRate(e.target.value)} className="h-7 rounded-sm text-xs mono mt-0.5" />
        </div>
        <div className="w-20">
          <label className="text-[9px] uppercase tracking-wider text-muted-foreground">Gain</label>
          <Input data-testid="capture-gain" value={gain} disabled={running}
            onChange={(e) => setGain(e.target.value)} placeholder="auto" className="h-7 rounded-sm text-xs mono mt-0.5" />
        </div>
      </div>
      <div>
        <label className="text-[9px] uppercase tracking-wider text-muted-foreground">Nom (optionnel)</label>
        <Input data-testid="capture-name" value={name} disabled={running}
          onChange={(e) => setName(e.target.value)} placeholder="auto : capture_arfcnX_horodatage"
          className="h-7 rounded-sm text-xs mono mt-0.5" />
      </div>
      <label className="flex items-center gap-2 text-[10px] text-muted-foreground cursor-pointer">
        <Switch checked={autoDecode} onCheckedChange={setAutoDecode} disabled={running} data-testid="capture-auto-decode" />
        Décoder automatiquement après l'enregistrement
      </label>
      <p className="text-[9px] mono text-signal-warning" data-testid="capture-est">
        ≈ {estMb} Mo pour {secs} s à {rate.toLocaleString("fr-FR")} éch/s
      </p>
      {running ? (
        <Button data-testid="capture-stop-btn" size="sm" variant="outline" onClick={() => stopM.mutate()}
          className="w-full h-8 gap-1.5 rounded-sm text-xs border-signal-alert text-signal-alert">
          <Stop size={13} /> Arrêter
        </Button>
      ) : (
        <Button data-testid="capture-start-btn" size="sm" onClick={() => startM.mutate()}
          disabled={startM.isPending || !rtlOk || (!arfcn.trim() && !freq.trim())}
          className="w-full h-8 gap-1.5 rounded-sm text-xs">
          <Waveform size={13} /> Enregistrer
        </Button>
      )}
      {st && st.phase !== "idle" && (
        <div className="border border-border rounded-sm p-2 space-y-1" data-testid="capture-status">
          <div className="flex items-center gap-2">
            <span className={`text-[9px] mono px-1.5 py-0.5 rounded-sm border ${running
              ? "border-signal-active/40 text-signal-active" : "border-border text-muted-foreground"}`}>
              {st.phase}
            </span>
            {st.filename && <span className="mono text-[9px] truncate flex-1">{st.filename}</span>}
          </div>
          {st.progress != null && (
            <div className="h-1 bg-surface-elevated rounded-sm overflow-hidden">
              <div className="h-full bg-signal-active transition-all" style={{ width: `${Math.round(st.progress * 100)}%` }} />
            </div>
          )}
          {st.quality && (
            <div data-testid="capture-quality"
              className={`rounded-sm border px-2 py-1.5 space-y-1 ${st.quality.level === "good"
                ? "border-signal-trusted/40 bg-signal-trusted/5"
                : st.quality.level === "weak" ? "border-signal-warning/40 bg-signal-warning/5"
                  : "border-signal-alert/40 bg-signal-alert/5"}`}>
              <div className="flex items-center gap-1.5">
                <span className={`text-[9px] uppercase tracking-wider ${st.quality.level === "good"
                  ? "text-signal-trusted" : st.quality.level === "weak" ? "text-signal-warning" : "text-signal-alert"}`}>
                  Qualité
                </span>
                <span className="text-[10px]">{st.quality.verdict}</span>
              </div>
              <div className="mono text-[9px] text-muted-foreground flex gap-3 flex-wrap">
                <span>RMS {st.quality.rms_dbfs} dBFS</span>
                <span>crête {st.quality.peak}</span>
                <span className={st.quality.clip_ratio > 0.01 ? "text-signal-alert" : ""}>écrêtage {(st.quality.clip_ratio * 100).toFixed(2)} %</span>
                <span>DC {st.quality.dc_i}/{st.quality.dc_q}</span>
              </div>
            </div>
          )}
          {st.error && <div className="text-[10px] text-signal-alert" data-testid="capture-error">{st.error}</div>}
          <pre className="mono text-[9px] leading-snug text-muted-foreground whitespace-pre-wrap break-all max-h-24 overflow-auto">
            {(st.log || []).slice(-6).join("\n")}
          </pre>
        </div>
      )}
    </div>
  );
}


function FileRow({ f, selected, onSelect, onDelete }) {
  return (
    <div data-testid={`decfile-${f.name}`}
      className={`px-2 py-1.5 rounded-sm border transition-colors cursor-pointer ${selected
        ? "border-primary bg-primary/10" : "border-transparent hover:bg-white/5 hover:border-border"}`}
      onClick={() => onSelect(f.name)}>
      <div className="flex items-center gap-2">
        <span className="text-xs truncate flex-1">{f.name}</span>
        <button data-testid={`decfile-del-${f.name}`} title="Supprimer"
          onClick={(e) => { e.stopPropagation(); onDelete(f.name); }}
          className="text-muted-foreground hover:text-signal-alert shrink-0">
          <Trash size={13} />
        </button>
      </div>
      <div className="mono text-[10px] text-muted-foreground mt-0.5 flex gap-2">
        <span className="text-signal-active">{KIND_LABEL[f.kind] || f.kind}</span>
        <span>{fmtBytes(f.size)}</span>
        <span className="ml-auto">{new Date(f.mtime * 1000).toLocaleString("fr-FR")}</span>
      </div>
    </div>
  );
}

export default function FileDecoder() {
  const { active } = useSession();
  const id = active?.id;
  const qc = useQueryClient();
  const fileInput = useRef(null);
  const logRef = useRef(null);

  const [file, setFile] = useState("");
  const [mode, setMode] = useState("BCCH");
  const [slots, setSlots] = useState("0");
  const [subslot, setSubslot] = useState("");
  const [arfcn, setArfcn] = useState("");
  const [freq, setFreq] = useState("");
  const [sampRate, setSampRate] = useState("1000000");
  const [ppm, setPpm] = useState("0");
  const [a5, setA5] = useState("1");
  const [kc, setKc] = useState("");
  const [codec, setCodec] = useState("FR");
  const [subChannel, setSubChannel] = useState("0");
  const [multiRate, setMultiRate] = useState("");
  const [voiceBoundary, setVoiceBoundary] = useState(false);
  const [verbose, setVerbose] = useState(true);
  const [printBursts, setPrintBursts] = useState(false);
  const [upPct, setUpPct] = useState(null);

  const { data: tools } = useQuery({ queryKey: ["decode-tools"], queryFn: api.decodeTools, refetchInterval: 30000 });
  const { data: files } = useQuery({ queryKey: ["decode-files"], queryFn: api.decodeFiles, refetchInterval: 6000 });
  const { data: st } = useQuery({
    queryKey: ["decode-status", id], queryFn: () => api.decodeFileStatus(id),
    enabled: !!id, refetchInterval: 1200,
  });
  const { data: artifacts } = useQuery({
    queryKey: ["decode-artifacts", id], queryFn: () => api.artifacts(id),
    enabled: !!id, refetchInterval: 6000,
  });

  const startM = useMutation({
    mutationFn: (overrideFile) => api.decodeFileStart(id, {
      file: overrideFile || file, mode,
      timeslots: slots.split(/[^0-9]+/).filter((s) => s !== "").map(Number),
      subslot: subslot === "" ? undefined : Number(subslot),
      arfcn: arfcn === "" ? undefined : Number(arfcn),
      freq_mhz: arfcn === "" && freq !== "" ? parseFloat(freq.replace(",", ".")) : undefined,
      samp_rate: Number(sampRate), ppm: parseFloat(ppm) || 0,
      a5: Number(a5), kc: kc.trim() || undefined,
      codec, sub_channel: Number(subChannel), multi_rate: multiRate.trim() || undefined,
      voice_boundary: voiceBoundary, verbose, print_bursts: printBursts,
    }),
    onSuccess: () => { toast.success("Décodage lancé"); qc.invalidateQueries({ queryKey: ["decode-status", id] }); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Décodage impossible"),
  });
  const stopM = useMutation({
    mutationFn: () => api.decodeFileStop(id),
    onSuccess: () => toast.info("Décodage arrêté"),
  });
  const delM = useMutation({
    mutationFn: (name) => api.decodeDeleteFile(name),
    onSuccess: (r) => { toast.info(`${r.deleted} supprimé`); if (file === r.deleted) setFile(""); qc.invalidateQueries({ queryKey: ["decode-files"] }); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Suppression impossible"),
  });

  const upload = async (f) => {
    const total = Math.max(1, Math.ceil(f.size / CHUNK));
    const uid = `up_${Date.now()}`;
    setUpPct(0);
    try {
      for (let i = 0; i < total; i++) {
        const fd = new FormData();
        fd.append("file", f.slice(i * CHUNK, (i + 1) * CHUNK), f.name);
        fd.append("upload_id", uid);
        fd.append("index", String(i));
        fd.append("total", String(total));
        fd.append("filename", f.name);
        const r = await api.decodeUploadChunk(fd);
        setUpPct(Math.round(((i + 1) / total) * 100));
        if (r.done) { setFile(r.filename); toast.success(`${r.filename} téléversé (${fmtBytes(r.size)})`); }
      }
      qc.invalidateQueries({ queryKey: ["decode-files"] });
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Téléversement échoué");
    } finally {
      setUpPct(null);
    }
  };

  useEffect(() => {
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight;
  }, [st?.log?.length]);

  const onCaptured = (filename, autoDecode) => {
    setFile(filename);
    qc.invalidateQueries({ queryKey: ["decode-files"] });
    if (autoDecode) {
      if (!tools?.grgsm_decode) { toast.error("grgsm_decode introuvable — décodage auto impossible"); return; }
      startM.mutate(filename);
    }
  };

  if (!active) return <EmptyState />;

  const running = !!st?.running;
  const list = files?.files || [];
  const voices = (artifacts || []).filter((a) => a.type === "speech-wav" || a.type === "speech");
  const isTch = mode === "TCHF" || mode === "TCHH";
  const hasSubslot = mode === "BCCH_SDCCH4" || mode === "SDCCH8";
  const selected = list.find((f) => f.name === file);
  const freqHit = freq.trim() && !arfcn ? freqToArfcn(freq.replace(",", ".")) : null;

  return (
    <div className="flex h-full min-h-0">
      {/* Files */}
      <div className="w-80 shrink-0 border-r border-border bg-surface flex flex-col min-h-0">
        <div className="px-3 py-2 border-b border-border flex items-center gap-2">
          <FileAudio size={15} className="text-primary" />
          <span className="text-xs font-semibold uppercase tracking-wide flex-1">Fichiers à décoder</span>
          <button data-testid="decfiles-refresh" onClick={() => qc.invalidateQueries({ queryKey: ["decode-files"] })}
            className="text-muted-foreground hover:text-foreground"><ArrowsClockwise size={13} /></button>
        </div>
        <div className="p-3 border-b border-border space-y-2">
          <input ref={fileInput} type="file" className="hidden" data-testid="decfile-input"
            onChange={(e) => { const f = e.target.files?.[0]; if (f) upload(f); e.target.value = ""; }} />
          <Button data-testid="decfile-upload-btn" size="sm" variant="outline" disabled={upPct !== null}
            onClick={() => fileInput.current?.click()}
            className="w-full h-8 gap-1.5 rounded-sm text-xs">
            <UploadSimple size={14} /> {upPct !== null ? `Téléversement ${upPct}%` : "Téléverser une capture"}
          </Button>
          {upPct !== null && (
            <div className="h-1 bg-surface-elevated rounded-sm overflow-hidden">
              <div className="h-full bg-signal-active transition-all" style={{ width: `${upPct}%` }} />
            </div>
          )}
          <p className="text-[10px] text-muted-foreground leading-snug">
            Ou déposez vos fichiers dans <span className="mono text-foreground/70">{files?.capture_dir}</span> ·
            cfile, bursts ou I/Q brut <span className="mono">rtl_sdr</span> (converti automatiquement).
          </p>
        </div>
        <CfileCapture onDone={onCaptured} />
        {voices.length > 0 && (
          <div className="p-3 border-b border-border space-y-2" data-testid="decode-voices">
            <div className="flex items-center gap-1.5">
              <SpeakerHigh size={13} className="text-signal-active" />
              <span className="text-[10px] font-semibold uppercase tracking-wide flex-1">Voix décodées ({voices.length})</span>
            </div>
            <div className="space-y-2 max-h-48 overflow-auto">
              {voices.slice(0, 8).map((a) => (
                <div key={a.id} data-testid={`voice-${a.id}`} className="space-y-1">
                  <div className="mono text-[9px] text-muted-foreground truncate">{a.filename} · {fmtBytes(a.size)}</div>
                  {a.type === "speech-wav" ? (
                    <audio controls preload="none" src={api.downloadUrl(a.id)}
                      className="w-full h-8" data-testid={`voice-audio-${a.id}`} />
                  ) : (
                    <a href={api.downloadUrl(a.id)} data-testid={`voice-dl-${a.id}`}
                      className="inline-flex items-center gap-1 text-[10px] text-signal-active hover:underline">
                      <DownloadSimple size={12} /> Télécharger (brut, non converti)
                    </a>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}
        <ScrollArea className="flex-1">
          <div className="p-2 space-y-1" data-testid="decode-file-list">
            {list.length === 0 && (
              <div className="text-xs text-muted-foreground text-center py-6">Aucun fichier</div>
            )}
            {list.map((f) => (
              <FileRow key={f.path} f={f} selected={file === f.name} onSelect={setFile}
                onDelete={(n) => delM.mutate(n)} />
            ))}
          </div>
        </ScrollArea>
      </div>

      {/* Options + run */}
      <div className="flex-1 min-w-0 flex flex-col min-h-0">
        <div className="px-4 py-2 border-b border-border flex items-center gap-2 flex-wrap">
          <span className="mono text-xs text-primary">grgsm_decode</span>
          <span className="text-[11px] text-muted-foreground flex-1">
            Décodage réel d'une capture : canaux de contrôle, trafic, déchiffrement A5 si la clé Kc est connue.
            Les trames décodées repartent en GSMTAP (UDP 4729) et sont ingérées par l'application.
          </span>
          {!tools?.grgsm_decode && (
            <span data-testid="decode-unavailable" className="text-[10px] mono px-2 py-1 rounded-sm border border-signal-alert/40 text-signal-alert">
              grgsm_decode introuvable — disponible en local
            </span>
          )}
        </div>

        <ScrollArea className="flex-1">
          <div className="p-4 space-y-4">
            {/* Row 1: channel */}
            <div className="flex flex-wrap items-end gap-3">
              <div>
                <label className="text-[10px] uppercase tracking-wider text-muted-foreground">Mode</label>
                <Select value={mode} onValueChange={setMode} disabled={running}>
                  <SelectTrigger className="h-8 w-[170px] rounded-sm text-xs mt-1" data-testid="dec-mode">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {(tools?.modes || []).map((m) => <SelectItem key={m} value={m}>{m}</SelectItem>)}
                  </SelectContent>
                </Select>
              </div>
              <div>
                <label className="text-[10px] uppercase tracking-wider text-muted-foreground">Timeslots</label>
                <Input data-testid="dec-timeslots" value={slots} onChange={(e) => setSlots(e.target.value)}
                  disabled={running} placeholder="0 ou 0,1,2" className="h-8 w-[110px] rounded-sm text-xs mono mt-1" />
              </div>
              {hasSubslot && (
                <div>
                  <label className="text-[10px] uppercase tracking-wider text-muted-foreground">Sous-slot</label>
                  <Input data-testid="dec-subslot" value={subslot} onChange={(e) => setSubslot(e.target.value)}
                    disabled={running} placeholder="tous" className="h-8 w-[80px] rounded-sm text-xs mono mt-1" />
                </div>
              )}
              <div>
                <label className="text-[10px] uppercase tracking-wider text-muted-foreground">ARFCN</label>
                <Input data-testid="dec-arfcn" value={arfcn}
                  onChange={(e) => { setArfcn(e.target.value); if (e.target.value) setFreq(""); }}
                  disabled={running} placeholder="44" className="h-8 w-[90px] rounded-sm text-xs mono mt-1" />
              </div>
              <div>
                <label className="text-[10px] uppercase tracking-wider text-muted-foreground">ou MHz</label>
                <Input data-testid="dec-freq" value={freq}
                  onChange={(e) => { setFreq(e.target.value); if (e.target.value) setArfcn(""); }}
                  disabled={running} placeholder="943.8" className="h-8 w-[100px] rounded-sm text-xs mono mt-1" />
              </div>
              <div>
                <label className="text-[10px] uppercase tracking-wider text-muted-foreground">Samp. rate</label>
                <Input data-testid="dec-samprate" value={sampRate} onChange={(e) => setSampRate(e.target.value)}
                  disabled={running} className="h-8 w-[110px] rounded-sm text-xs mono mt-1" />
              </div>
              <div>
                <label className="text-[10px] uppercase tracking-wider text-muted-foreground">ppm</label>
                <Input data-testid="dec-ppm" value={ppm} onChange={(e) => setPpm(e.target.value)}
                  disabled={running} className="h-8 w-[70px] rounded-sm text-xs mono mt-1" />
              </div>
            </div>
            <div className="mono text-[10px] min-h-[14px]" data-testid="dec-freq-hint">
              {arfcn.trim() ? (
                <span className="text-muted-foreground">
                  {arfcnToFreq(arfcn) ? `ARFCN ${parseInt(arfcn)} ↔ ${arfcnToFreq(arfcn)} MHz · ${arfcnBand(arfcn)}` : `ARFCN ${arfcn} hors plage GSM`}
                </span>
              ) : freqHit ? (
                <span className="text-signal-active">{parseFloat(freq)} MHz ↔ ARFCN {freqHit.arfcn} · {freqHit.band}</span>
              ) : freq.trim() ? (
                <span className="text-signal-warning">hors grille GSM — la correction d'offset sera approximative</span>
              ) : (
                <span className="text-muted-foreground">sans ARFCN ni fréquence : décodage sans correction automatique d'offset</span>
              )}
            </div>

            {/* Row 2: decryption */}
            <div className="flex flex-wrap items-end gap-3 pt-2 border-t border-border/60">
              <span className="text-[10px] uppercase tracking-wider text-muted-foreground flex items-center gap-1 w-full">
                <LockKey size={12} /> Déchiffrement (optionnel — uniquement si vous détenez légitimement la clé Kc)
              </span>
              <div>
                <label className="text-[10px] uppercase tracking-wider text-muted-foreground">Version A5</label>
                <Select value={a5} onValueChange={setA5} disabled={running}>
                  <SelectTrigger className="h-8 w-[110px] rounded-sm text-xs mt-1" data-testid="dec-a5">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {["1", "2", "3"].map((v) => <SelectItem key={v} value={v}>A5/{v}</SelectItem>)}
                  </SelectContent>
                </Select>
              </div>
              <div className="flex-1 min-w-[240px]">
                <label className="text-[10px] uppercase tracking-wider text-muted-foreground">Clé Kc</label>
                <Input data-testid="dec-kc" value={kc} onChange={(e) => setKc(e.target.value)} disabled={running}
                  placeholder="1234567890ABCDEF  ou  0x12,0x34,…" className="h-8 rounded-sm text-xs mono mt-1" />
              </div>
            </div>

            {/* Row 3: TCH */}
            {isTch && (
              <div className="flex flex-wrap items-end gap-3 pt-2 border-t border-border/60" data-testid="dec-tch-options">
                <span className="text-[10px] uppercase tracking-wider text-muted-foreground w-full">Canal de trafic</span>
                <div>
                  <label className="text-[10px] uppercase tracking-wider text-muted-foreground">Codec</label>
                  <Select value={codec} onValueChange={setCodec} disabled={running}>
                    <SelectTrigger className="h-8 w-[130px] rounded-sm text-xs mt-1" data-testid="dec-codec">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {(tools?.codecs || []).map((c) => <SelectItem key={c} value={c}>{c}</SelectItem>)}
                    </SelectContent>
                  </Select>
                </div>
                {mode === "TCHH" && (
                  <div>
                    <label className="text-[10px] uppercase tracking-wider text-muted-foreground">Sous-canal</label>
                    <Select value={subChannel} onValueChange={setSubChannel} disabled={running}>
                      <SelectTrigger className="h-8 w-[100px] rounded-sm text-xs mt-1" data-testid="dec-subchannel">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="0">0</SelectItem>
                        <SelectItem value="1">1</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                )}
                <div>
                  <label className="text-[10px] uppercase tracking-wider text-muted-foreground">MultiRate (hex)</label>
                  <Input data-testid="dec-multirate" value={multiRate} onChange={(e) => setMultiRate(e.target.value)}
                    disabled={running} placeholder="28111a40" className="h-8 w-[130px] rounded-sm text-xs mono mt-1" />
                </div>
                <label className="flex items-center gap-2 text-[11px] text-muted-foreground cursor-pointer h-8">
                  <Switch checked={voiceBoundary} onCheckedChange={setVoiceBoundary} disabled={running} data-testid="dec-voice-boundary" />
                  Détection des bornes de parole
                </label>
              </div>
            )}

            {/* Row 4: verbosity + run */}
            <div className="flex flex-wrap items-center gap-4 pt-2 border-t border-border/60">
              <label className="flex items-center gap-2 text-[11px] text-muted-foreground cursor-pointer">
                <Switch checked={verbose} onCheckedChange={setVerbose} disabled={running} data-testid="dec-verbose" />
                Messages décodés (-v)
              </label>
              <label className="flex items-center gap-2 text-[11px] text-muted-foreground cursor-pointer">
                <Switch checked={printBursts} onCheckedChange={setPrintBursts} disabled={running} data-testid="dec-print-bursts" />
                Bursts bruts (-p)
              </label>
              {running ? (
                <Button data-testid="dec-stop-btn" size="sm" variant="outline" onClick={() => stopM.mutate()}
                  className="h-8 gap-1.5 rounded-sm border-signal-alert text-signal-alert ml-auto">
                  <Stop size={14} /> Arrêter
                </Button>
              ) : (
                <Button data-testid="dec-start-btn" size="sm" onClick={() => startM.mutate()}
                  disabled={!file || startM.isPending || !tools?.grgsm_decode}
                  className="h-8 gap-1.5 rounded-sm ml-auto">
                  <Play size={14} /> Décoder {selected ? `« ${selected.name} »` : ""}
                </Button>
              )}
            </div>

            {/* Status */}
            {st && st.phase !== "idle" && (
              <div className="border border-border rounded-sm" data-testid="dec-status">
                <div className="px-3 py-2 flex items-center gap-3 flex-wrap border-b border-border/60">
                  <span className={`text-[10px] mono px-1.5 py-0.5 rounded-sm border ${running
                    ? "border-signal-active/40 text-signal-active" : "border-border text-muted-foreground"}`}>
                    {st.phase}
                  </span>
                  <span className="mono text-[10px] text-muted-foreground">{st.input} · {st.mode} · TS {(st.timeslots || []).join(",")}</span>
                  <span className="mono text-[10px] ml-auto">
                    {st.lines} ligne(s) · <span className="text-signal-trusted">{st.frames} trame(s) ingérée(s)</span>
                    {st.cipher_frames ? ` · ${st.cipher_frames} Cipher Mode` : ""}
                    {st.ciphering ? ` · A5 ${st.ciphering}` : ""}
                  </span>
                </div>
                {st.error && <div className="px-3 py-1.5 text-[11px] text-signal-alert" data-testid="dec-error">{st.error}</div>}
                {(st.artifacts || []).length > 0 && (
                  <div className="px-3 py-2 space-y-1.5 border-b border-border/60" data-testid="dec-artifacts">
                    {st.artifacts.map((a) => (
                      <div key={a.id} className="flex items-center gap-2">
                        <span className="mono text-[10px] flex-1 truncate">{a.filename} · {fmtBytes(a.size)}</span>
                        {a.type === "speech-wav" && (
                          <audio controls src={api.downloadUrl(a.id)} className="h-7" data-testid={`dec-audio-${a.id}`} />
                        )}
                        <a href={api.downloadUrl(a.id)} data-testid={`dec-dl-${a.id}`}>
                          <Button size="sm" variant="outline" className="h-6 px-2 rounded-sm text-[10px] gap-1">
                            <DownloadSimple size={12} /> Télécharger
                          </Button>
                        </a>
                      </div>
                    ))}
                  </div>
                )}
                <pre ref={logRef} data-testid="dec-log"
                  className="mono text-[10px] leading-relaxed text-muted-foreground whitespace-pre-wrap break-all px-3 py-2 bg-black/40 max-h-72 overflow-auto">
                  {(st.log || []).join("\n")}
                </pre>
              </div>
            )}
          </div>
        </ScrollArea>
      </div>
    </div>
  );
}
