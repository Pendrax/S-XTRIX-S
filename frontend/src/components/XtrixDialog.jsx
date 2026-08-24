import React, { useState, useEffect } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger, DialogFooter, DialogDescription } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { CloudArrowDown, PlugsConnected, Plugs, CheckCircle, Lightning } from "@phosphor-icons/react";
import { fmtDate } from "@/lib/format";
import { toast } from "sonner";

const DEFAULT_URL = "https://mobile-security-scan-5.preview.emergentagent.com";
const INTERVALS = [5, 10, 15, 30, 60];

function RealtimeModule() {
  const qc = useQueryClient();
  const { data: rt } = useQuery({
    queryKey: ["xtrix-realtime"], queryFn: api.xtrixRealtimeStatus, refetchInterval: 4000,
  });
  const { data: sessions = [] } = useQuery({ queryKey: ["sessions"], queryFn: api.listSessions });
  const [interval_, setIntervalV] = useState(10);
  const [target, setTarget] = useState("");

  useEffect(() => {
    if (rt?.interval) setIntervalV(rt.interval);
    if (rt?.session_id) setTarget(rt.session_id);
  }, [rt?.interval, rt?.session_id]);

  const enabled = !!rt?.enabled;
  const running = !!rt?.running;

  const mut = useMutation({
    mutationFn: (payload) => api.xtrixRealtime(payload),
    onSuccess: (s) => {
      qc.invalidateQueries({ queryKey: ["xtrix-realtime"] });
      qc.invalidateQueries({ queryKey: ["sessions"] });
      toast[s.enabled ? "success" : "info"](s.enabled
        ? `Temps réel activé (toutes les ${s.interval}s → ${s.session_name || "session dédiée"})`
        : "Synchronisation temps réel arrêtée");
    },
    onError: (e) => toast.error(e?.response?.data?.detail || "Action temps réel impossible"),
  });

  const toggle = (v) => mut.mutate({ enabled: v, interval: interval_, session_id: sidVal() });
  const applyInterval = (v) => { const n = parseInt(v); setIntervalV(n); if (enabled) mut.mutate({ enabled: true, interval: n, session_id: sidVal() }); };
  const applyTarget = (v) => { setTarget(v); if (enabled) mut.mutate({ enabled: true, interval: interval_, session_id: (v && v !== "__auto__") ? v : null }); };
  function sidVal() { return (target && target !== "__auto__") ? target : null; }

  return (
    <div className="rounded-sm border border-border bg-surface-elevated p-3 space-y-3" data-testid="xtrix-realtime-module">
      <div className="flex items-center gap-2">
        <Lightning size={16} weight="fill" className={running ? "text-signal-active" : "text-muted-foreground"} />
        <span className="text-xs font-medium flex-1">Synchronisation temps réel</span>
        {running && <span className="flex items-center gap-1 text-[10px] mono text-signal-active"><span className="w-1.5 h-1.5 rounded-full bg-signal-active animate-pulse-dot" /> LIVE</span>}
        <Switch checked={enabled} onCheckedChange={toggle} data-testid="xtrix-realtime-switch" />
      </div>

      <div className="grid grid-cols-2 gap-2">
        <div className="space-y-1">
          <Label className="text-[10px] text-muted-foreground">Intervalle</Label>
          <Select value={String(interval_)} onValueChange={applyInterval}>
            <SelectTrigger data-testid="xtrix-realtime-interval" className="h-8 bg-surface border-border rounded-sm text-xs">
              <SelectValue />
            </SelectTrigger>
            <SelectContent className="bg-surface-elevated border-border">
              {INTERVALS.map((s) => <SelectItem key={s} value={String(s)}>{s} secondes</SelectItem>)}
            </SelectContent>
          </Select>
        </div>
        <div className="space-y-1">
          <Label className="text-[10px] text-muted-foreground">Session cible</Label>
          <Select value={target} onValueChange={applyTarget}>
            <SelectTrigger data-testid="xtrix-realtime-target" className="h-8 bg-surface border-border rounded-sm text-xs">
              <SelectValue placeholder="Session dédiée (auto)" />
            </SelectTrigger>
            <SelectContent className="bg-surface-elevated border-border">
              <SelectItem value="__auto__">Session dédiée (auto)</SelectItem>
              {sessions.map((s) => <SelectItem key={s.id} value={s.id}>{s.name}</SelectItem>)}
            </SelectContent>
          </Select>
        </div>
      </div>

      <div className="text-[10px] mono text-muted-foreground space-y-0.5">
        <div>Cible : {rt?.session_name || "—"}</div>
        <div>Dernière synchro : {rt?.last ? fmtDate(rt.last) : "—"}{running ? ` · ${rt?.count ?? 0} cellules` : ""}</div>
        {rt?.error && <div className="text-signal-alert">Erreur : {rt.error}</div>}
        <div className="text-signal-active/80">Persistant — reprend automatiquement après redémarrage.</div>
      </div>
    </div>
  );
}

export function XtrixDialog() {
  const [open, setOpen] = useState(false);
  const [baseUrl, setBaseUrl] = useState(DEFAULT_URL);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const qc = useQueryClient();

  const { data: status } = useQuery({
    queryKey: ["xtrix-status"], queryFn: api.xtrixStatus, refetchInterval: 6000,
  });
  const connected = !!status?.connected;

  useEffect(() => {
    if (status?.base_url) setBaseUrl(status.base_url);
    if (status?.email) setEmail(status.email);
  }, [status?.base_url, status?.email]);

  const connectM = useMutation({
    mutationFn: () => api.xtrixConnect({ base_url: baseUrl.trim(), email: email.trim(), password }),
    onSuccess: () => {
      toast.success("S XTRIX S connecté");
      setPassword("");
      qc.invalidateQueries({ queryKey: ["xtrix-status"] });
    },
    onError: (e) => toast.error(e?.response?.data?.detail || "Connexion refusée"),
  });
  const disconnectM = useMutation({
    mutationFn: () => api.xtrixDisconnect(),
    onSuccess: () => { toast.info("S XTRIX S déconnecté"); qc.invalidateQueries({ queryKey: ["xtrix-status"] }); qc.invalidateQueries({ queryKey: ["xtrix-realtime"] }); },
  });

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <button data-testid="xtrix-trigger"
          className="flex items-center gap-1.5 text-xs mono px-2 py-1 rounded-sm border border-border bg-surface-elevated hover:bg-white/5 transition-colors"
          title={connected ? "S XTRIX S connecté" : "Connecter S XTRIX S"}>
          <span className={`w-1.5 h-1.5 rounded-full ${connected ? "bg-signal-trusted animate-pulse-dot" : "bg-signal-unknown"}`} />
          <span className={connected ? "text-signal-trusted" : "text-signal-unknown"}>S XTRIX</span>
        </button>
      </DialogTrigger>
      <DialogContent className="bg-surface border-border sm:max-w-md" data-testid="xtrix-dialog">
        <DialogHeader>
          <DialogTitle className="font-sans flex items-center gap-2">
            <CloudArrowDown size={18} className="text-primary" /> Source S XTRIX S
          </DialogTitle>
          <DialogDescription className="text-xs text-muted-foreground">
            Connectez votre moniteur de cellules S XTRIX S pour importer de <b>vraies</b> cellules détectées (aucune donnée simulée).
          </DialogDescription>
        </DialogHeader>

        {connected ? (
          <div className="space-y-3 py-2">
            <div className="flex items-center gap-2 p-2.5 rounded-sm border border-signal-trusted/40 bg-signal-trusted/5" data-testid="xtrix-connected">
              <CheckCircle size={18} className="text-signal-trusted shrink-0" />
              <div className="text-xs">
                <div className="font-medium text-signal-trusted">Connecté — {status?.email}</div>
                <div className="text-muted-foreground mono text-[10px] mt-0.5 break-all">{status?.base_url}</div>
              </div>
            </div>

            <RealtimeModule />

            {status?.last_error && <div className="text-[11px] mono text-signal-alert">Erreur : {status.last_error}</div>}

            <Button data-testid="xtrix-disconnect-btn" variant="destructive" className="w-full rounded-sm gap-1.5"
              onClick={() => disconnectM.mutate()} disabled={disconnectM.isPending}>
              <Plugs size={15} /> Déconnecter
            </Button>
          </div>
        ) : (
          <div className="space-y-3 py-2">
            <div className="space-y-1.5">
              <Label className="text-xs text-muted-foreground">URL S XTRIX S</Label>
              <Input data-testid="xtrix-url-input" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)}
                className="bg-surface-elevated border-border rounded-sm mono text-xs h-8" />
            </div>
            <div className="space-y-1.5">
              <Label className="text-xs text-muted-foreground">Email</Label>
              <Input data-testid="xtrix-email-input" type="email" value={email} onChange={(e) => setEmail(e.target.value)}
                placeholder="vous@exemple.com" className="bg-surface-elevated border-border rounded-sm h-8" />
            </div>
            <div className="space-y-1.5">
              <Label className="text-xs text-muted-foreground">Mot de passe</Label>
              <Input data-testid="xtrix-password-input" type="password" value={password} onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••" className="bg-surface-elevated border-border rounded-sm h-8"
                onKeyDown={(e) => e.key === "Enter" && connectM.mutate()} />
            </div>
            <DialogFooter>
              <Button data-testid="xtrix-connect-btn" onClick={() => connectM.mutate()} disabled={connectM.isPending}
                className="rounded-sm w-full gap-1.5">
                <PlugsConnected size={15} /> {connectM.isPending ? "Connexion…" : "Connecter"}
              </Button>
            </DialogFooter>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
