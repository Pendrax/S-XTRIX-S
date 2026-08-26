import React, { useState, useEffect } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Heartbeat, PaperPlaneTilt, CheckCircle, XCircle, ShieldWarning, Scan, ListDashes } from "@phosphor-icons/react";
import { toast } from "sonner";

function Stat({ label, value, tone }) {
  return (
    <div className="border border-border rounded-sm px-3 py-2 bg-surface">
      <div className="text-[9px] uppercase tracking-wider text-muted-foreground">{label}</div>
      <div className={`mono text-sm font-bold ${tone || "text-foreground"}`}>{value}</div>
    </div>
  );
}

export default function Station() {
  const qc = useQueryClient();
  const { data: st } = useQuery({ queryKey: ["station"], queryFn: api.stationStatus, refetchInterval: 3000 });
  const { data: journal } = useQuery({ queryKey: ["station-events"], queryFn: () => api.stationEvents(120), refetchInterval: 4000 });

  const [webhook, setWebhook] = useState("");
  const [events, setEvents] = useState({ a50: true, paging: true, imsi: true });
  const [watchdog, setWatchdog] = useState(true);
  const [band, setBand] = useState("GSM900");
  const [dwell, setDwell] = useState("20");
  const [rtl433, setRtl433] = useState(false);
  const [rtlBands, setRtlBands] = useState("433.92, 868.3, 915.0");
  const [hydrated, setHydrated] = useState(false);

  useEffect(() => {
    if (st && !hydrated) {
      setWebhook(st.webhook_url || "");
      setEvents({ a50: st.events?.a50 ?? true, paging: st.events?.paging ?? true, imsi: st.events?.imsi ?? true });
      setWatchdog(st.sweep_watchdog ?? true);
      setBand(st.sweep_band || "GSM900");
      setDwell(String(st.dwell_s ?? 20));
      setRtl433(st.rtl433_watchdog ?? false);
      setRtlBands((st.rtl433_bands || [433.92, 868.3, 915.0]).join(", "));
      setHydrated(true);
    }
  }, [st, hydrated]);

  const cfg = (extra = {}) => ({
    webhook_url: webhook, events, sweep_watchdog: watchdog,
    sweep_source: "band", sweep_band: band, dwell_s: Number(dwell) || 20,
    rtl433_watchdog: rtl433,
    rtl433_bands: rtlBands.split(",").map((s) => parseFloat(s.trim())).filter((n) => !isNaN(n)),
    ...extra,
  });

  const saveM = useMutation({
    mutationFn: (extra) => api.stationConfig(cfg(extra)),
    onSuccess: () => { toast.success("Configuration station enregistrée"); qc.invalidateQueries({ queryKey: ["station"] }); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Enregistrement impossible"),
  });
  const testM = useMutation({
    mutationFn: api.stationTest,
    onSuccess: (r) => { r.ok ? toast.success(`Webhook OK (HTTP ${r.status})`) : toast.error(`Webhook échoué : ${r.error || r.status}`); qc.invalidateQueries({ queryKey: ["station"] }); },
  });

  const enabled = !!st?.enabled;
  const running = !!st?.running;
  const deliveries = (st?.deliveries || []).slice().reverse();
  const bands = st?.sweep_bands || ["GSM900", "EGSM900", "DCS1800", "GSM850"];

  return (
    <div className="flex flex-col h-full min-h-0" data-testid="station-page">
      <div className="px-4 py-2.5 border-b border-border flex items-center gap-3 flex-wrap">
        <Heartbeat size={16} className={running ? "text-signal-active" : "text-muted-foreground"} />
        <span className="text-sm font-semibold">Station 24/7</span>
        <span className={`text-[10px] mono px-1.5 py-0.5 rounded-sm border ${enabled
          ? "border-signal-active/40 text-signal-active" : "border-border text-muted-foreground"}`} data-testid="station-state">
          {enabled ? (running ? "ACTIVE" : "ACTIVÉE") : "INACTIVE"}
        </span>
        <div className="ml-auto flex items-center gap-2">
          <span className="text-[11px] text-muted-foreground">Surveillance</span>
          <Switch data-testid="station-enable" checked={enabled}
            onCheckedChange={(v) => saveM.mutate({ enabled: v })} />
        </div>
      </div>

      <ScrollArea className="flex-1">
        <div className="p-4 space-y-4 max-w-3xl">
          <p className="text-[11px] text-muted-foreground leading-snug">
            Mode station autonome : un <span className="font-semibold">watchdog</span> maintient le balayage automatique des ARFCN en marche
            et envoie une alerte à votre <span className="font-semibold">webhook</span> sur bascule <span className="mono">A5/0</span>, <span className="mono">paging flood</span> ou <span className="mono">nouvelle IMSI</span>.
            Nécessite la clé RTL-SDR (local) pour le balayage ; l'envoi webhook fonctionne partout.
          </p>

          {/* Status tiles */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2" data-testid="station-status">
            <Stat label="Boucle" value={running ? "en marche" : "arrêtée"} tone={running ? "text-signal-active" : "text-muted-foreground"} />
            <Stat label="Balayage" value={st?.sweep_running ? "actif" : "inactif"} tone={st?.sweep_running ? "text-signal-active" : "text-muted-foreground"} />
            <Stat label="Écoute GSMTAP" value={st?.capture_listening ? "oui" : "non"} />
            <Stat label="Alertes envoyées" value={st?.alerts_sent ?? 0} tone="text-signal-warning" />
          </div>
          {st?.last_error && <div className="text-[11px] text-signal-alert" data-testid="station-error">{st.last_error}</div>}

          {/* Webhook */}
          <div className="border border-border rounded-sm p-3 space-y-2">
            <div className="text-[10px] uppercase tracking-wider text-muted-foreground">Webhook</div>
            <div className="flex items-end gap-2">
              <div className="flex-1">
                <label className="text-[9px] uppercase tracking-wider text-muted-foreground">URL (http/https)</label>
                <Input data-testid="station-webhook" value={webhook} onChange={(e) => setWebhook(e.target.value)}
                  placeholder="https://votre-serveur/hook  ou  Discord/Slack webhook" className="h-9 rounded-sm text-xs mono mt-0.5" />
              </div>
              <Button data-testid="station-test" variant="outline" onClick={() => testM.mutate()}
                disabled={testM.isPending || !webhook.trim()} className="h-9 gap-1.5 rounded-sm text-[11px]">
                <PaperPlaneTilt size={14} /> Tester
              </Button>
            </div>
            <p className="text-[10px] text-muted-foreground">POST JSON : <span className="mono">{`{type, severity, message, data, ts}`}</span>. Les réseaux locaux (LAN) sont autorisés.</p>
          </div>

          {/* Events */}
          <div className="border border-border rounded-sm p-3 space-y-2" data-testid="station-events">
            <div className="text-[10px] uppercase tracking-wider text-muted-foreground">Événements déclencheurs</div>
            {[["a50", "🔴 Bascule chiffrement A5/0 (downgrade)"], ["paging", "📟 Paging flood (IMSI-catcher)"], ["imsi", "🕵️ Nouvelle IMSI captée"]].map(([k, label]) => (
              <div key={k} className="flex items-center justify-between">
                <span className="text-xs">{label}</span>
                <Switch data-testid={`station-ev-${k}`} checked={!!events[k]}
                  onCheckedChange={(v) => setEvents((e) => ({ ...e, [k]: v }))} />
              </div>
            ))}
          </div>

          {/* Watchdog */}
          <div className="border border-border rounded-sm p-3 space-y-3" data-testid="station-watchdog">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold">Watchdog du balayage (station autonome)</span>
              <Switch data-testid="station-wd-toggle" checked={watchdog} onCheckedChange={setWatchdog} />
            </div>
            <div className="flex items-end gap-3">
              <div className="w-48">
                <label className="text-[9px] uppercase tracking-wider text-muted-foreground">Bande GSM</label>
                <Select value={band} onValueChange={setBand} disabled={!watchdog}>
                  <SelectTrigger data-testid="station-band" className="h-9 mt-0.5 rounded-sm text-xs mono bg-surface border-border"><SelectValue /></SelectTrigger>
                  <SelectContent className="bg-surface-elevated border-border">
                    {bands.map((b) => <SelectItem key={b} value={b} className="text-xs mono">{b}</SelectItem>)}
                  </SelectContent>
                </Select>
              </div>
              <div className="w-28">
                <label className="text-[9px] uppercase tracking-wider text-muted-foreground">Séjour (s/canal)</label>
                <Input data-testid="station-dwell" value={dwell} disabled={!watchdog} onChange={(e) => setDwell(e.target.value)}
                  className="h-9 rounded-sm text-xs mono mt-0.5" />
              </div>
            </div>
            <p className="text-[10px] text-muted-foreground">Relance le balayage s'il s'arrête, avec capture SDCCH automatique (A5 réel) sur le canal le plus fort à chaque tour.</p>
          </div>

          {/* rtl_433 continuous */}
          <div className="border border-border rounded-sm p-3 space-y-3" data-testid="station-rtl433">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold flex items-center gap-1.5"><Scan size={13} className="text-signal-active" /> Surveillance rtl_433 continue (capteurs Sub-GHz)</span>
              <Switch data-testid="station-rtl433-toggle" checked={rtl433} onCheckedChange={setRtl433} />
            </div>
            <div>
              <label className="text-[9px] uppercase tracking-wider text-muted-foreground">Bandes (MHz, séparées par des virgules)</label>
              <Input data-testid="station-rtl433-bands" value={rtlBands} disabled={!rtl433} onChange={(e) => setRtlBands(e.target.value)}
                className="h-9 rounded-sm text-xs mono mt-0.5" placeholder="433.92, 868.3, 915.0" />
            </div>
            <p className="text-[10px] text-muted-foreground">Écoute périodiquement chaque bande avec <span className="mono">rtl_433</span> et journalise les capteurs/télécommandes vus (dédupliqués). Partage la clé RTL-SDR avec le balayage (temps partagé). Matériel local requis.</p>
          </div>

          <Button data-testid="station-save" onClick={() => saveM.mutate({})} disabled={saveM.isPending}
            className="h-9 rounded-sm">Enregistrer la configuration</Button>

          {/* Event journal (A5/0 noté en continu) */}
          <div className="space-y-1" data-testid="station-journal">
            <div className="text-[10px] uppercase tracking-wider text-muted-foreground flex items-center gap-1.5">
              <ListDashes size={12} /> Journal des événements ({journal?.count || 0})
            </div>
            {(journal?.events || []).length === 0 ? (
              <div className="text-[11px] text-muted-foreground py-3">Aucun événement journalisé. Chaque bascule A5/0, paging flood, nouvelle IMSI ou capteur rtl_433 apparaîtra ici.</div>
            ) : (
              (journal.events).map((e, i) => (
                <div key={i} data-testid={`station-journal-${i}`} className={`flex items-center gap-2 border rounded-sm px-2 py-1 text-[11px] ${
                  e.severity === "critical" ? "border-signal-alert/40 bg-signal-alert/5"
                  : e.severity === "warning" ? "border-signal-warning/30" : "border-border/50"}`}>
                  <span className={`mono text-[9px] px-1 py-0.5 rounded-sm shrink-0 ${
                    e.severity === "critical" ? "text-signal-alert" : e.severity === "warning" ? "text-signal-warning" : "text-signal-active"}`}>{e.type}</span>
                  <span className="mono text-[9px] text-muted-foreground shrink-0">{e.ts ? new Date(e.ts * 1000).toLocaleTimeString() : ""}</span>
                  <span className="truncate flex-1">{e.message}</span>
                </div>
              ))
            )}
          </div>

          {/* Deliveries */}
          <div className="space-y-1" data-testid="station-deliveries">
            <div className="text-[10px] uppercase tracking-wider text-muted-foreground flex items-center gap-1.5">
              <ShieldWarning size={12} /> Dernières livraisons webhook
            </div>
            {deliveries.length === 0 ? (
              <div className="text-[11px] text-muted-foreground py-3">Aucune alerte envoyée pour l'instant.</div>
            ) : (
              deliveries.map((d, i) => (
                <div key={i} data-testid={`station-delivery-${i}`} className="flex items-center gap-2 border border-border/50 rounded-sm px-2 py-1 text-[11px]">
                  {d.ok ? <CheckCircle size={13} className="text-signal-active shrink-0" /> : <XCircle size={13} className="text-signal-alert shrink-0" />}
                  <span className="mono text-[9px] text-muted-foreground shrink-0">{d.ts ? new Date(d.ts * 1000).toLocaleTimeString() : ""}</span>
                  <span className="mono text-[10px] text-primary shrink-0">{d.type}</span>
                  <span className="truncate flex-1">{d.message}</span>
                  <span className="mono text-[9px] text-muted-foreground shrink-0">{d.ok ? `HTTP ${d.status}` : (d.error || d.status || "échec")}</span>
                </div>
              ))
            )}
          </div>
        </div>
      </ScrollArea>
    </div>
  );
}
