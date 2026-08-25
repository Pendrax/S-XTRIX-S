import React, { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useSession } from "@/context/SessionContext";
import { EmptyState } from "@/components/common";
import { fmtBytes, copyToClipboard } from "@/lib/format";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Broadcast, WifiSlash, CellTower, FileArrowDown, DownloadSimple, ShieldCheck, Copy, Play, Stop, ListDashes, Trash } from "@phosphor-icons/react";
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
  const [host, setHost] = useState("127.0.0.1");
  const [port, setPort] = useState("4729");
  const [arfcn, setArfcn] = useState("");
  const [gain, setGain] = useState("auto");

  const { data: tools } = useQuery({ queryKey: ["capture-tools"], queryFn: api.captureTools, refetchInterval: 15000 });
  const { data: liveStatus } = useQuery({ queryKey: ["live", id], queryFn: () => api.liveStatus(id), enabled: !!id, refetchInterval: 2000 });
  const { data: livemon } = useQuery({ queryKey: ["livemon", id], queryFn: () => api.livemonStatus(id), enabled: !!id, refetchInterval: 2000 });
  const { data: artifacts = [] } = useQuery({ queryKey: ["artifacts", id], queryFn: () => api.artifacts(id), enabled: !!id, refetchInterval: 5000 });

  const { data: cap } = useQuery({ queryKey: ["capture-frames"], queryFn: () => api.captureFrames(0), refetchInterval: 1200 });
  const frames = cap?.frames || [];
  const clearM = useMutation({ mutationFn: () => api.clearCaptureFrames(), onSuccess: () => qc.invalidateQueries({ queryKey: ["capture-frames"] }) });

  const liveOn = liveStatus?.running;
  const liveM = useMutation({
    mutationFn: () => liveOn ? api.liveStop(id) : api.liveStart(id, { host, port: parseInt(port) }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["live", id] }); toast[liveOn ? "info" : "success"](liveOn ? "Flux arrêté" : `GSMTAP → ${host}:${port}`); },
  });

  const lmOn = livemon?.running;
  const lmM = useMutation({
    mutationFn: () => lmOn ? api.livemonStop(id) : api.livemonStart(id, { arfcn: arfcn ? parseInt(arfcn) : undefined, gain }),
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
          {/* Live GSMTAP frames captured from UDP 4729 */}
          <div className="lg:col-span-2 border border-border bg-surface rounded-sm flex flex-col" data-testid="live-frames-card">
            <div className="px-3 py-2 border-b border-border flex items-center gap-2">
              <ListDashes size={15} className="text-signal-active" />
              <span className="text-xs font-semibold uppercase tracking-wide">Trames GSMTAP en direct</span>
              <span className="ml-auto text-[10px] mono" style={{ color: cap?.listening ? "#10B981" : "#71717a" }}>
                {cap?.listening ? "à l'écoute UDP 4729" : "listener inactif"} · {cap?.total_received ?? 0} reçues
              </span>
              <button data-testid="clear-frames" onClick={() => clearM.mutate()} className="text-muted-foreground hover:text-foreground ml-2" title="Vider"><Trash size={13} /></button>
            </div>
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
                      {f.plmn ? `${f.plmn}${f.cid != null ? " / " + f.cid : ""}` : (f.signal_dbm != null ? `${f.signal_dbm} dBm` : "—")}
                    </span>
                  </div>
                ))}
              </div>
            </ScrollArea>
          </div>

          {/* Simulated GSMTAP stream */}
          <Card title="Flux live GSMTAP (simulateur)" icon={Broadcast}
            badge={liveOn ? "EN COURS" : "ARRÊTÉ"} badgeColor={liveOn ? "#10B981" : "#71717a"}>
            <p className="text-[11px] text-muted-foreground mb-3">
              Diffuse les observations de la session en trames GSMTAP vers une cible UDP. Fonctionne sans matériel (données du simulateur).
            </p>
            <div className="flex items-center gap-2 mb-3">
              <Input data-testid="cap-host" value={host} onChange={(e) => setHost(e.target.value)} className="h-8 bg-surface-elevated border-border rounded-sm mono text-xs w-32" />
              <Input data-testid="cap-port" value={port} onChange={(e) => setPort(e.target.value)} className="h-8 bg-surface-elevated border-border rounded-sm mono text-xs w-20" />
              <Button data-testid="cap-live-toggle" size="sm" onClick={() => liveM.mutate()}
                variant={liveOn ? "destructive" : "default"} className="h-8 gap-1.5 rounded-sm flex-1">
                {liveOn ? <><WifiSlash size={14} /> Stop</> : <><Play size={14} weight="fill" /> Diffuser</>}
              </Button>
            </div>
            <div className="mono text-[11px] text-muted-foreground">
              Cible : <span className="text-foreground/80">{liveStatus?.host || host}:{liveStatus?.port || port}</span> ·
              Paquets envoyés : <span className="text-signal-active">{liveStatus?.packets_sent ?? 0}</span>
            </div>
          </Card>

          {/* Real grgsm_livemon */}
          <Card title="grgsm_livemon (RTL-SDR réel)" icon={CellTower}
            badge={lmOn ? "EN COURS" : (tools?.livemon_available ? "PRÊT" : "INDISPONIBLE")}
            badgeColor={lmOn ? "#10B981" : (tools?.livemon_available ? "#06B6D4" : "#EF4444")}>
            <p className="text-[11px] text-muted-foreground mb-3">
              Lance <span className="mono">grgsm_livemon_headless</span> sur un ARFCN et pousse le vrai GSMTAP vers Wireshark. Nécessite un RTL-SDR + gr-gsm en local.
            </p>
            {!tools?.hardware_ready && (
              <div className="mb-3 text-[11px] text-signal-alert bg-signal-alert/10 border border-signal-alert/30 rounded-sm px-2 py-1.5" data-testid="livemon-unavailable">
                Matériel RTL-SDR absent dans cet environnement — disponible en local Ubuntu.
              </div>
            )}
            <div className="flex items-center gap-2 mb-3">
              <Input data-testid="cap-arfcn" value={arfcn} onChange={(e) => setArfcn(e.target.value)} placeholder="ARFCN (ex: 45)" className="h-8 bg-surface-elevated border-border rounded-sm mono text-xs w-28" />
              <Input data-testid="cap-gain" value={gain} onChange={(e) => setGain(e.target.value)} placeholder="gain" className="h-8 bg-surface-elevated border-border rounded-sm mono text-xs w-20" />
              <Button data-testid="cap-livemon-toggle" size="sm" onClick={() => lmM.mutate()}
                disabled={!tools?.hardware_ready && !lmOn}
                variant={lmOn ? "destructive" : "default"} className="h-8 gap-1.5 rounded-sm flex-1">
                {lmOn ? <><Stop size={14} weight="fill" /> Stop</> : <><Play size={14} weight="fill" /> Lancer</>}
              </Button>
            </div>
            <div className="mono text-[11px] text-muted-foreground">
              {lmOn ? <>PID {livemon.pid} · {livemon.freq_mhz} MHz → {livemon.target}</> : "Processus inactif"}
            </div>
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
