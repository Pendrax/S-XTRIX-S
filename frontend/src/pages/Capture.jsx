import React, { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useSession } from "@/context/SessionContext";
import { EmptyState } from "@/components/common";
import { RadioDiagnostics } from "@/components/RadioDiagnostics";
import { SiObserved } from "@/components/SiObserved";
import { SdcchCapture } from "@/components/SdcchCapture";
import { SweepAuto } from "@/components/SweepAuto";
import { fmtBytes, copyToClipboard } from "@/lib/format";
import { arfcnToFreq, arfcnBand, freqToArfcn } from "@/lib/gsm";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Broadcast, CellTower, FileArrowDown, DownloadSimple, ShieldCheck, Copy, Play, Stop, ListDashes, Trash, Crosshair } from "@phosphor-icons/react";
import { Switch } from "@/components/ui/switch";
import { toast } from "sonner";

function Card({ title, icon: Icon, badge, badgeColor, children }) {
  return (
    <div className="border border-border bg-surface rounded-sm flex flex-col">
      <div className="px-3 py-2 border-b border-border flex items-center gap-2">
        {Icon && <Icon size={15} className="text-muted-foreground" />}
        <span className="text-xs font-semibold uppercase tracking-wide">{title}</span>
        {badge && <span className="ml-auto text-[10px] mono px-1.5 py-0.5 rounded-sm border border-border" style={{ color: badgeColor }}>{badge}</span>}
      </div>
      <div className="p-3">{children}</div>
    </div>
  );
}

export default function Capture() {
  const { active } = useSession();
  const id = active?.id;
  const qc = useQueryClient();
  const [arfcn, setArfcn] = useState("");
  const [freq, setFreq] = useState("");
  const [gain, setGain] = useState("auto");
  const [recentFreqs, setRecentFreqs] = useState(() => {
    try { return JSON.parse(localStorage.getItem("sdr_recent_freqs") || "[]"); } catch { return []; }
  });

  const freqHit = freq.trim() ? freqToArfcn(freq.replace(",", ".")) : null;
  const arfcnFreq = arfcn.trim() ? arfcnToFreq(arfcn) : null;
  const pushRecent = (mhz) => {
    const next = [mhz, ...recentFreqs.filter((f) => f !== mhz)].slice(0, 6);
    setRecentFreqs(next);
    localStorage.setItem("sdr_recent_freqs", JSON.stringify(next));
  };

  const { data: tools } = useQuery({ queryKey: ["capture-tools"], queryFn: api.captureTools, refetchInterval: 15000 });
  const { data: livemon } = useQuery({ queryKey: ["livemon", id], queryFn: () => api.livemonStatus(id), enabled: !!id, refetchInterval: 2000 });
  const { data: artifacts = [] } = useQuery({ queryKey: ["artifacts", id], queryFn: () => api.artifacts(id), enabled: !!id, refetchInterval: 5000 });

  const { data: cap } = useQuery({ queryKey: ["capture-frames"], queryFn: () => api.captureFrames(0), refetchInterval: 1200 });
  const frames = cap?.frames || [];
  const rate = cap?.rate_5s ?? 0;
  const ingest = cap?.ingest;
  const clearM = useMutation({ mutationFn: () => api.clearCaptureFrames(), onSuccess: () => qc.invalidateQueries({ queryKey: ["capture-frames"] }) });

  const { data: points = [] } = useQuery({ queryKey: ["points", id], queryFn: () => api.getPoints(id), enabled: !!id, refetchInterval: 10000 });

  const ingestM = useMutation({
    mutationFn: (enabled) => api.captureIngest(id, enabled),
    onSuccess: (s) => {
      qc.invalidateQueries({ queryKey: ["capture-frames"] });
      toast[s.enabled ? "success" : "info"](s.enabled
        ? "Ingestion activée : les trames SI3 deviennent des cellules"
        : "Ingestion désactivée");
    },
    onError: (e) => toast.error(e?.response?.data?.detail || "Ingestion impossible"),
  });

  const pointM = useMutation({
    mutationFn: (p) => api.addPoint(p),
    onSuccess: () => { toast.success("Position enregistrée"); qc.invalidateQueries({ queryKey: ["points", id] }); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Position non enregistrée"),
  });

  const useGps = () => {
    if (!navigator.geolocation) return toast.error("Géolocalisation indisponible dans ce navigateur");
    navigator.geolocation.getCurrentPosition(
      (pos) => pointM.mutate({
        session_id: id, name: "Position GPS", lat: pos.coords.latitude, lon: pos.coords.longitude,
        source: "gps", accuracy_m: pos.coords.accuracy, notes: "Capture GSMTAP live",
      }),
      (err) => toast.error(`GPS refusé : ${err.message}`),
      { enableHighAccuracy: true, timeout: 10000 });
  };

  const lmOn = livemon?.running;
  const lmM = useMutation({
    mutationFn: () => {
      if (lmOn) return api.livemonStop(id);
      const mhz = freq.trim() ? parseFloat(freq.replace(",", ".")) : null;
      if (mhz) pushRecent(mhz);
      return api.livemonStart(id, mhz
        ? { freq_mhz: mhz, gain }
        : { arfcn: arfcn ? parseInt(arfcn) : undefined, gain });
    },
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["livemon", id] }); toast[lmOn ? "info" : "success"](lmOn ? "grgsm_livemon arrêté" : "grgsm_livemon démarré"); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Impossible de démarrer grgsm_livemon"),
  });

  const exportM = useMutation({
    mutationFn: () => api.exportPcap(id),
    onSuccess: (a) => { toast.success(`PCAP généré · ${a.packets} paquets`); qc.invalidateQueries({ queryKey: ["artifacts", id] }); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Export impossible"),
  });

  const wiresharkCmd = tools?.wireshark_hint || 'wireshark -k -Y gsmtap -i lo';

  if (!active) return <EmptyState />;

  return (
    <div className="flex flex-col h-full">
      <div className="shrink-0 flex items-center gap-2 px-4 py-2 border-b border-border bg-signal-trusted/5">
        <ShieldCheck size={16} className="text-signal-trusted shrink-0" />
        <p className="text-[11px] text-muted-foreground">
          <span className="text-signal-trusted font-medium">Capture signalling GSMTAP</span> exploitable dans Wireshark (BCCH/CCCH).
          <span className="text-foreground/70"> Signalisation de diffusion uniquement — aucun contenu SMS/voix/données usager.</span>
        </p>
      </div>

      <ScrollArea className="flex-1">
        <div className="p-4 grid grid-cols-1 lg:grid-cols-2 gap-4 max-w-6xl">
          <RadioDiagnostics sessionId={id} />
          <SiObserved />
          <SweepAuto sessionId={id} />
          <SdcchCapture sessionId={id} />

          {/* Live GSMTAP frames captured from UDP 4729 */}
          <div className="lg:col-span-2 border border-border bg-surface rounded-sm flex flex-col" data-testid="live-frames-card">
            <div className="px-3 py-2 border-b border-border flex items-center gap-2 flex-wrap">
              <ListDashes size={15} className="text-signal-active" />
              <span className="text-xs font-semibold uppercase tracking-wide">Trames GSMTAP en direct</span>
              <span data-testid="frame-rate" className="text-[11px] mono px-1.5 py-0.5 rounded-sm border"
                style={{ color: rate > 0 ? "#10B981" : "#71717a", borderColor: rate > 0 ? "#10B98155" : "#3f3f46" }}>
                {rate} trames/s
              </span>
              <span className="text-[10px] mono text-muted-foreground">
                pic 30 s : {cap?.rate_30s ?? 0}/s · {cap?.total_received ?? 0} reçues
                {ingest?.enabled ? ` · ${ingest.ingested} ingérées · ${ingest.cells} cellule(s)` : ""}
              </span>
              <span className="ml-auto text-[10px] mono" style={{ color: cap?.listening ? "#10B981" : "#71717a" }}>
                {cap?.listening ? "à l'écoute UDP 4729" : "listener inactif"}
              </span>
              <div className="flex items-center gap-1.5 h-7 px-2 rounded-sm border border-border bg-surface-elevated"
                data-testid="ingest-toggle">
                <span className={`text-[10px] ${ingest?.enabled ? "text-signal-trusted" : "text-muted-foreground"}`}>
                  Ingérer en cellules
                </span>
                <Switch checked={!!ingest?.enabled} onCheckedChange={(v) => ingestM.mutate(v)}
                  data-testid="ingest-switch" />
              </div>
              <button data-testid="clear-frames" onClick={() => clearM.mutate()} className="text-muted-foreground hover:text-foreground ml-1" title="Vider"><Trash size={13} /></button>
            </div>
            {ingest?.enabled && points.length === 0 && (
              <div className="px-3 py-1.5 border-b border-border/60 flex items-center gap-2 bg-signal-alert/10" data-testid="ingest-no-position">
                <span className="text-[11px] text-signal-alert flex-1">
                  Position inconnue : les cellules ingérées n'apparaîtront pas sur la carte tant qu'aucun point de mesure n'existe.
                </span>
                <Button data-testid="use-gps-btn" size="sm" variant="outline" className="h-6 gap-1 rounded-sm border-border text-[10px]"
                  onClick={useGps} disabled={pointM.isPending}>
                  <Crosshair size={12} /> Utiliser ma position GPS
                </Button>
              </div>
            )}
            {ingest?.last_error && (
              <div className="px-3 py-1 text-[10px] mono text-signal-alert border-b border-border/60" data-testid="ingest-error">
                Ingestion : {ingest.last_error}
              </div>
            )}
            <div className="grid grid-cols-[56px_1fr_58px_44px_1.4fr_110px] gap-2 px-3 py-1.5 text-[10px] uppercase tracking-wide text-muted-foreground border-b border-border/60">
              <span>#</span><span>Canal</span><span>ARFCN</span><span>TS</span><span>Message L3</span><span>PLMN / CID</span>
            </div>
            <ScrollArea className="h-[280px]">
              <div className="divide-y divide-border/40" data-testid="live-frames-list">
                {frames.length === 0 && (
                  <div className="text-[11px] text-muted-foreground text-center py-12 px-6 leading-relaxed">
                    Aucune trame pour l'instant. Lancez <b>grgsm_livemon</b> sur un ARFCN (carte ci-dessous) —
                    les trames GSMTAP décodées s'afficheront ici <b>en continu</b>.
                  </div>
                )}
                {[...frames].reverse().map((f) => (
                  <div key={f.seq} data-testid={`frame-${f.seq}`}
                    className="grid grid-cols-[56px_1fr_58px_44px_1.4fr_110px] gap-2 px-3 py-1 text-[10px] mono hover:bg-white/5">
                    <span className="text-muted-foreground">{f.seq}</span>
                    <span className="text-signal-active truncate">{f.channel_type}</span>
                    <span>{f.arfcn}</span>
                    <span className="text-muted-foreground">{f.timeslot}</span>
                    <span className="text-foreground/80 truncate">{f.msg_type || "—"}</span>
                    <span className="text-muted-foreground truncate">
                      {f.plmn ? `${f.plmn}${f.cid != null ? " / " + f.cid : ""}`
                        : f.ciphering ? `A5 : ${f.ciphering}`
                          : f.neighbours ? `BA ${f.neighbours} voisins`
                            : (f.signal_dbm != null ? `${f.signal_dbm} dBm` : "—")}
                    </span>
                  </div>
                ))}
              </div>
            </ScrollArea>
          </div>

          {/* Real grgsm_livemon */}
          <Card title="grgsm_livemon (RTL-SDR réel)" icon={CellTower}
            badge={lmOn ? "EN COURS" : (tools?.livemon_available ? "PRÊT" : "INDISPONIBLE")}
            badgeColor={lmOn ? "#10B981" : (tools?.livemon_available ? "#06B6D4" : "#EF4444")}>
            <p className="text-[11px] text-muted-foreground mb-3">
              Lance <span className="mono">grgsm_livemon_headless</span> sur un <b>ARFCN</b> ou une <b>fréquence saisie à la main</b> (MHz) et pousse le vrai GSMTAP vers Wireshark. Nécessite un RTL-SDR + gr-gsm en local.
              {" "}
              <Link to="/decoder" data-testid="cap-decoder-link" className="text-signal-active hover:underline">
                Décoder un fichier de capture (SDCCH / TCH / A5) →
              </Link>
            </p>
            {!tools?.hardware_ready && (
              <div className="mb-3 text-[11px] text-signal-alert bg-signal-alert/10 border border-signal-alert/30 rounded-sm px-2 py-1.5" data-testid="livemon-unavailable">
                Matériel RTL-SDR absent dans cet environnement — disponible en local Ubuntu.
              </div>
            )}
            <div className="flex items-center gap-2 mb-1.5">
              <Input data-testid="cap-arfcn" value={arfcn}
                onChange={(e) => { setArfcn(e.target.value); if (e.target.value) setFreq(""); }}
                placeholder="ARFCN (ex: 45)" className="h-8 bg-surface-elevated border-border rounded-sm mono text-xs w-28" />
              <span className="text-[10px] text-muted-foreground">ou</span>
              <Input data-testid="cap-freq" value={freq}
                onChange={(e) => { setFreq(e.target.value); if (e.target.value) setArfcn(""); }}
                placeholder="MHz (ex: 943.8)" className="h-8 bg-surface-elevated border-border rounded-sm mono text-xs w-32" />
              <Input data-testid="cap-gain" value={gain} onChange={(e) => setGain(e.target.value)} placeholder="gain" className="h-8 bg-surface-elevated border-border rounded-sm mono text-xs w-20" />
              <Button data-testid="cap-livemon-toggle" size="sm" onClick={() => lmM.mutate()}
                disabled={!tools?.hardware_ready && !lmOn}
                variant={lmOn ? "destructive" : "default"} className="h-8 gap-1.5 rounded-sm flex-1">
                {lmOn ? <><Stop size={14} weight="fill" /> Stop</> : <><Play size={14} weight="fill" /> Lancer</>}
              </Button>
            </div>
            <div className="mono text-[10px] mb-2 min-h-[14px]" data-testid="cap-freq-hint">
              {freq.trim() ? (freqHit ? (
                <span className="text-signal-active">
                  {parseFloat(freq.replace(",", "."))} MHz ↔ ARFCN {freqHit.arfcn} · {freqHit.band}
                  {freqHit.offsetKhz ? ` · écart ${freqHit.offsetKhz} kHz du centre du canal` : ""}
                </span>
              ) : (
                <span className="text-signal-warning">
                  hors grille GSM (canaux de 200 kHz) — la capture est lancée quand même, aucune trame n'est probable
                </span>
              )) : arfcn.trim() ? (
                <span className="text-muted-foreground">
                  {arfcnFreq ? `ARFCN ${parseInt(arfcn)} ↔ ${arfcnFreq} MHz · ${arfcnBand(arfcn)}` : `ARFCN ${arfcn} hors plage GSM`}
                </span>
              ) : null}
            </div>
            {recentFreqs.length > 0 && (
              <div className="flex items-center gap-1.5 flex-wrap mb-3" data-testid="cap-recent-freqs">
                <span className="text-[10px] uppercase tracking-wider text-muted-foreground">Récentes</span>
                {recentFreqs.map((f) => (
                  <button key={f} data-testid={`cap-recent-${f}`} onClick={() => { setFreq(String(f)); setArfcn(""); }}
                    className="mono text-[10px] px-1.5 py-0.5 rounded-sm border border-border text-muted-foreground hover:text-signal-active hover:border-signal-active/50 transition-colors">
                    {f}
                  </button>
                ))}
              </div>
            )}
            <div className="mono text-[11px] text-muted-foreground">
              {lmOn ? <>PID {livemon.pid} · {livemon.freq_mhz} MHz → {livemon.target}</> : "Processus inactif"}
            </div>
            {livemon?.cmd && (
              <div className="mono text-[10px] text-muted-foreground/70 mt-1 break-all">$ {livemon.cmd}</div>
            )}
            {livemon?.stderr_tail?.length > 0 && (
              <details className="mt-2 border border-border/60 rounded-sm" data-testid="livemon-log">
                <summary className="px-2 py-1 text-[10px] uppercase tracking-wide text-muted-foreground cursor-pointer hover:bg-white/5">
                  Sortie grgsm_livemon {livemon.exit_code != null ? `· arrêté (code ${livemon.exit_code})` : ""}
                </summary>
                <pre className="mono text-[10px] text-muted-foreground whitespace-pre-wrap break-all px-2 py-1.5 bg-black/40 border-t border-border/60 max-h-40 overflow-auto">
                  {livemon.stderr_tail.join("\n")}
                </pre>
              </details>
            )}
          </Card>

          {/* PCAP export */}
          <Card title="Fichier PCAP GSMTAP" icon={FileArrowDown}>
            <p className="text-[11px] text-muted-foreground mb-3">
              Génère un PCAP rejouable de toutes les observations de la session, ouvrable directement dans Wireshark.
            </p>
            <Button data-testid="cap-export-pcap" size="sm" onClick={() => exportM.mutate()} disabled={exportM.isPending} className="h-8 gap-1.5 rounded-sm mb-3">
              <FileArrowDown size={14} /> {exportM.isPending ? "Génération…" : "Générer PCAP"}
            </Button>
            <div className="space-y-1.5" data-testid="cap-artifacts">
              {artifacts.length === 0 && <div className="text-[11px] text-muted-foreground">Aucun fichier généré</div>}
              {artifacts.map((a) => (
                <a key={a.id} href={api.downloadUrl(a.id)} className="flex items-center gap-2 text-[11px] mono px-2 py-1.5 rounded-sm border border-border hover:bg-white/5">
                  <DownloadSimple size={13} className="text-primary" />
                  {a.filename} <span className="text-muted-foreground">· {a.packets}pkt · {fmtBytes(a.size)}</span>
                </a>
              ))}
            </div>
          </Card>

          {/* Wireshark instructions */}
          <Card title="Ouvrir dans Wireshark" icon={Broadcast}>
            <p className="text-[11px] text-muted-foreground mb-3">
              Écoute le flux GSMTAP live sur l'interface loopback avec le filtre <span className="mono text-foreground/80">gsmtap</span> (UDP {tools?.gsmtap_port || 4729}).
            </p>
            <div className="flex items-center gap-2 bg-black/50 border border-border rounded-sm px-2 py-2">
              <code className="mono text-[11px] text-signal-active flex-1 break-all">{wiresharkCmd}</code>
              <button data-testid="cap-copy-cmd" onClick={async () => { const ok = await copyToClipboard(wiresharkCmd); toast[ok ? "success" : "error"](ok ? "Commande copiée" : "Copie impossible"); }}
                className="text-muted-foreground hover:text-foreground shrink-0"><Copy size={14} /></button>
            </div>
            <p className="text-[10px] text-muted-foreground mt-2">
              Wireshark détecté : <span className={tools?.wireshark ? "text-signal-trusted" : "text-signal-unknown"}>{tools?.wireshark ? "oui" : "non (local seulement)"}</span>
            </p>
          </Card>
        </div>
      </ScrollArea>
    </div>
  );
}
