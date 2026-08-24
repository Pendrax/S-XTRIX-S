import React from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useSession } from "@/context/SessionContext";
import { NewSessionDialog } from "@/components/NewSessionDialog";
import { XtrixDialog } from "@/components/XtrixDialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Button } from "@/components/ui/button";
import { Play, Stop, Usb, GpsFix } from "@phosphor-icons/react";
import { toast } from "sonner";

export function TopBar({ title }) {
  const { sessions, activeId, setActiveId, active } = useSession();
  const qc = useQueryClient();

  const { data: hw } = useQuery({ queryKey: ["hardware"], queryFn: api.hardware, refetchInterval: 15000 });
  const running = active?.status === "running";

  const startM = useMutation({
    mutationFn: () => api.startSession(activeId),
    onSuccess: () => { toast.success("Scan démarré"); qc.invalidateQueries({ queryKey: ["sessions"] }); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Impossible de démarrer le scan"),
  });
  const stopM = useMutation({
    mutationFn: () => api.stopSession(activeId),
    onSuccess: () => { toast.info("Scan arrêté"); qc.invalidateQueries({ queryKey: ["sessions"] }); },
  });

  return (
    <div className="h-14 shrink-0 border-b border-border bg-surface flex items-center gap-4 px-4 z-10">
      <h1 className="text-base font-semibold tracking-tight w-40 shrink-0">{title}</h1>

      <div className="flex items-center gap-2 flex-1 min-w-0">
        <span className="text-xs text-muted-foreground shrink-0">SESSION</span>
        <Select value={activeId || ""} onValueChange={setActiveId}>
          <SelectTrigger data-testid="session-select" className="h-8 w-64 bg-surface-elevated border-border rounded-sm text-sm">
            <SelectValue placeholder="Aucune session" />
          </SelectTrigger>
          <SelectContent className="bg-surface-elevated border-border">
            {sessions.map((s) => (
              <SelectItem key={s.id} value={s.id} data-testid={`session-option-${s.id}`}>
                <span className="flex items-center gap-2">
                  <span className={`w-1.5 h-1.5 rounded-full ${s.status === "running" ? "bg-signal-trusted animate-pulse-dot" : "bg-muted-foreground"}`} />
                  {s.name}
                </span>
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        {active && (
          running ? (
            <Button data-testid="stop-scan-btn" size="sm" variant="destructive" className="h-8 gap-1.5 rounded-sm"
              onClick={() => stopM.mutate()}>
              <Stop size={15} weight="fill" /> Arrêter
            </Button>
          ) : (
            <Button data-testid="start-scan-btn" size="sm" className="h-8 gap-1.5 rounded-sm bg-primary"
              onClick={() => startM.mutate()}>
              <Play size={15} weight="fill" /> Démarrer
            </Button>
          )
        )}
      </div>

      <div className="flex items-center gap-3 shrink-0">
        <HwBadge ok={hw?.rtl_sdr?.detected} label="RTL-SDR" icon={Usb} />
        <HwBadge ok={hw?.gps?.detected} label="GPS" icon={GpsFix} />
        <XtrixDialog />
        <NewSessionDialog />
      </div>
    </div>
  );
}

function HwBadge({ ok, label, icon: Icon }) {
  return (
    <div className="flex items-center gap-1.5 text-xs mono px-2 py-1 rounded-sm border border-border bg-surface-elevated"
      title={ok ? "Détecté" : "Non détecté (matériel local requis)"}>
      <Icon size={14} className={ok ? "text-signal-trusted" : "text-signal-unknown"} />
      <span className={ok ? "text-signal-trusted" : "text-signal-unknown"}>{label}</span>
    </div>
  );
}
