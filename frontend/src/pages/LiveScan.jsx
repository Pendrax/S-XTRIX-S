import React, { useRef, useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useSession } from "@/context/SessionContext";
import { EmptyState, StatCard } from "@/components/common";
import { LiveConsole } from "@/components/LiveConsole";
import { Timeline } from "@/components/Timeline";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Broadcast, WifiSlash, UploadSimple, CloudArrowDown } from "@phosphor-icons/react";
import { toast } from "sonner";

export default function LiveScan() {
  const { active } = useSession();
  const qc = useQueryClient();
  const fileRef = useRef(null);
  const [host, setHost] = useState("127.0.0.1");
  const [port, setPort] = useState("4729");
  const id = active?.id;
  const running = active?.status === "running";

  const { data: obs = [] } = useQuery({
    queryKey: ["obs", id], queryFn: () => api.observations(id, 250),
    enabled: !!id, refetchInterval: running ? 2000 : 6000,
  });
  const { data: events = [] } = useQuery({
    queryKey: ["events", id], queryFn: () => api.events({ session_id: id, limit: 100 }),
    enabled: !!id, refetchInterval: running ? 2000 : 6000,
  });
  const { data: summary } = useQuery({
    queryKey: ["summary", id], queryFn: () => api.summary(id),
    enabled: !!id, refetchInterval: running ? 2000 : 6000,
  });
  const { data: liveStatus } = useQuery({
    queryKey: ["live", id], queryFn: () => api.liveStatus(id),
    enabled: !!id, refetchInterval: 2000,
  });
  const { data: xtrix } = useQuery({
    queryKey: ["xtrix-status"], queryFn: api.xtrixStatus, refetchInterval: 6000,
  });
  const { data: autosync } = useQuery({
    queryKey: ["xtrix-autosync", id], queryFn: () => api.xtrixAutosyncStatus(id),
    enabled: !!id, refetchInterval: 4000,
  });

  const liveOn = liveStatus?.running;
  const liveM = useMutation({
    mutationFn: () => liveOn ? api.liveStop(id) : api.liveStart(id, { host, port: parseInt(port) }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["live", id] }); toast[liveOn ? "info" : "success"](liveOn ? "Flux GSMTAP arrêté" : `Flux GSMTAP → ${host}:${port}`); },
  });
  const importM = useMutation({
    mutationFn: (fd) => api.importFile(id, fd),
    onSuccess: (r) => { toast.success(`${r.imported} observations importées`); qc.invalidateQueries(); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Import échoué"),
  });
  const clearM = useMutation({
    mutationFn: () => api.clearObservations(id),
    onSuccess: (r) => { toast.info(`Console vidée (${r.cleared} trames)`); qc.invalidateQueries(); },
  });
  const syncM = useMutation({
    mutationFn: () => api.xtrixSync(id),
    onSuccess: (r) => { toast.success(`S XTRIX S : ${r.imported}/${r.cells} cellules synchronisées`); qc.invalidateQueries(); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Synchro S XTRIX S échouée"),
  });
  const autosyncM = useMutation({
    mutationFn: (enabled) => api.xtrixAutosync({ session_id: id, enabled, interval: 15 }),
    onSuccess: (s) => { qc.invalidateQueries({ queryKey: ["xtrix-autosync", id] }); toast[s.running ? "success" : "info"](s.running ? "Auto-sync S XTRIX S activée (15 s)" : "Auto-sync désactivée"); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Auto-sync impossible"),
  });

  const onFile = (e) => {
    const f = e.target.files?.[0];
    if (!f) return;
    const fd = new FormData(); fd.append("file", f);
    importM.mutate(fd);
    e.target.value = "";
  };

  if (!active) return <EmptyState />;
  const st = summary?.stats || {};
  const xtrixConnected = !!xtrix?.connected;
  const autoOn = !!autosync?.running;

  return (
    <div className="flex flex-col h-full p-3 gap-3">
      {/* Stats + controls */}
      <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-8 gap-2 shrink-0">
        <StatCard testid="stat-obs" label="Observations" value={st.observations ?? 0} color="#06B6D4" />
        <StatCard testid="stat-cells" label="Cellules" value={summary?.cells_total ?? 0} />
        <StatCard testid="stat-active" label="Actives" value={summary?.cells_active ?? 0} color="#10B981" />
        <StatCard testid="stat-lost" label="Perdues" value={summary?.cells_lost ?? 0} color="#EF4444" />
        <StatCard testid="stat-events" label="Événements" value={st.events ?? 0} color="#F59E0B" />
        <StatCard testid="stat-packets" label="Paquets TX" value={liveStatus?.packets_sent ?? 0} />
        <div className="col-span-2 lg:col-span-2 flex flex-col gap-1.5 border border-border bg-surface rounded-sm px-2 py-1.5">
          <span className="text-[10px] uppercase tracking-wider text-muted-foreground">Flux live GSMTAP</span>
          <div className="flex items-center gap-1.5">
            <Input value={host} onChange={(e) => setHost(e.target.value)} data-testid="gsmtap-host"
              className="h-7 bg-surface-elevated border-border rounded-sm mono text-xs px-2 w-24" />
            <Input value={port} onChange={(e) => setPort(e.target.value)} data-testid="gsmtap-port"
              className="h-7 bg-surface-elevated border-border rounded-sm mono text-xs px-2 w-14" />
            <Button data-testid="live-toggle-btn" size="sm" onClick={() => liveM.mutate()}
              variant={liveOn ? "destructive" : "default"} className="h-7 gap-1 rounded-sm text-xs flex-1">
              {liveOn ? <><WifiSlash size={14} /> Stop</> : <><Broadcast size={14} /> Diffuser</>}
            </Button>
          </div>
        </div>
      </div>

      {/* Sources row: import + S XTRIX sync */}
      <div className="flex items-center gap-2 shrink-0 flex-wrap">
        <input ref={fileRef} type="file" accept=".csv,.txt,.log" onChange={onFile} className="hidden" data-testid="import-input" />
        <Button data-testid="import-btn" size="sm" variant="outline" className="h-8 gap-1.5 rounded-sm border-border"
          onClick={() => fileRef.current?.click()} disabled={importM.isPending}>
          <UploadSimple size={15} /> Importer gr-gsm / CSV
        </Button>

        <Button data-testid="xtrix-sync-btn" size="sm" variant="outline" className="h-8 gap-1.5 rounded-sm border-border"
          onClick={() => syncM.mutate()} disabled={!xtrixConnected || syncM.isPending}
          title={xtrixConnected ? "Récupérer les vraies cellules depuis S XTRIX S" : "Connectez S XTRIX S (barre du haut)"}>
          <CloudArrowDown size={15} /> {syncM.isPending ? "Synchro…" : "Synchroniser S XTRIX S"}
        </Button>

        <div className="flex items-center gap-2 h-8 px-2.5 rounded-sm border border-border bg-surface" data-testid="xtrix-autosync-toggle">
          <span className={`text-[11px] ${autoOn ? "text-signal-trusted" : "text-muted-foreground"}`}>Auto-sync</span>
          <Switch checked={autoOn} disabled={!xtrixConnected} onCheckedChange={(v) => autosyncM.mutate(v)} data-testid="xtrix-autosync-switch" />
        </div>

        <span className="text-[11px] text-muted-foreground mono">
          RTL-SDR réel · {active.hardware} · {active.bands?.join(", ")}
          {xtrixConnected ? " · S XTRIX ✓" : ""}
          {autoOn ? ` · auto ${autosync?.count ?? 0}` : ""}
          {liveOn ? ` · LIVE ${liveStatus.host}:${liveStatus.port}` : ""}
        </span>
      </div>

      {/* Console + Timeline */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-3 flex-1 min-h-0">
        <div className="lg:col-span-2 border border-border bg-surface rounded-sm overflow-hidden min-h-0">
          <LiveConsole observations={obs} running={running}
            onClear={obs.length ? () => clearM.mutate() : undefined} />
        </div>
        <div className="border border-border bg-surface rounded-sm overflow-hidden min-h-0">
          <Timeline events={events} />
        </div>
      </div>
    </div>
  );
}
