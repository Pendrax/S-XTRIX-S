import React, { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "@/lib/api";
import { useSession } from "@/context/SessionContext";
import { useAuth } from "@/context/AuthContext";
import { NewSessionDialog } from "@/components/NewSessionDialog";
import { XtrixDialog } from "@/components/XtrixDialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Play, Stop, Usb, GpsFix, Bell, BellSlash, Lightning, UserCircle, SignOut, UserGear, ClipboardText, Export, FilePdf, FileCsv } from "@phosphor-icons/react";
import { isMuted, setMuted } from "@/lib/alerts";
import { APP_VERSION, BUILD_DATE } from "@/lib/version";
import { toast } from "sonner";

const ROLE_LABEL = { admin: "Administrateur", operator: "Opérateur", viewer: "Observateur" };

export function TopBar({ title }) {
  const { sessions, activeId, setActiveId, active } = useSession();
  const { canWrite } = useAuth();
  const qc = useQueryClient();
  const [muted, setMutedState] = useState(isMuted());

  const { data: hw } = useQuery({ queryKey: ["hardware"], queryFn: api.hardware, refetchInterval: 15000 });
  const { data: rt } = useQuery({ queryKey: ["xtrix-realtime"], queryFn: api.xtrixRealtimeStatus, refetchInterval: 5000 });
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
              onClick={() => stopM.mutate()} disabled={!canWrite}>
              <Stop size={15} weight="fill" /> Arrêter
            </Button>
          ) : (
            <Button data-testid="start-scan-btn" size="sm" className="h-8 gap-1.5 rounded-sm bg-primary"
              onClick={() => startM.mutate()} disabled={!canWrite}>
              <Play size={15} weight="fill" /> Démarrer
            </Button>
          )
        )}
      </div>

      <div className="flex items-center gap-3 shrink-0">
        <button data-testid="alerts-mute-btn" title={muted ? "Alertes menaces coupées" : "Alertes menaces actives"}
          onClick={() => { const m = !muted; setMuted(m); setMutedState(m); toast[m ? "info" : "success"](m ? "Alertes menaces coupées" : "Alertes menaces activées"); }}
          className={`w-8 h-8 flex items-center justify-center rounded-sm border border-border bg-surface-elevated hover:bg-white/5 transition-colors ${muted ? "text-muted-foreground" : "text-signal-alert"}`}>
          {muted ? <BellSlash size={16} /> : <Bell size={16} weight="fill" />}
        </button>
        <HwBadge ok={hw?.rtl_sdr?.detected} label="RTL-SDR" icon={Usb} />
        <HwBadge ok={hw?.gps?.detected} label="GPS" icon={GpsFix} />
        {rt?.running && (
          <span data-testid="realtime-badge" title={`Sync temps réel active (${rt.interval}s)`}
            className="flex items-center gap-1.5 text-xs mono px-2 py-1 rounded-sm border border-signal-active/40 bg-signal-active/10 text-signal-active">
            <Lightning size={13} weight="fill" />
            <span className="w-1.5 h-1.5 rounded-full bg-signal-active animate-pulse-dot" /> LIVE
          </span>
        )}
        <XtrixDialog />
        {canWrite && <NewSessionDialog />}
        <ReportMenu />
        <VersionBadge />
        <UserMenu />
      </div>
    </div>
  );
}

function ReportMenu() {
  const { active } = useSession();
  const [busy, setBusy] = useState(false);
  const run = async (format) => {
    if (!active) return;
    setBusy(true);
    try {
      const { sha } = await api.downloadReport(active.id, format);
      toast.success(`Rapport ${format.toUpperCase()} généré`, {
        description: sha ? `SHA-256 : ${sha.slice(0, 32)}…` : "Signé (chaîne de custody)",
        duration: 8000,
      });
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Génération du rapport impossible");
    } finally {
      setBusy(false);
    }
  };
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button data-testid="report-menu-btn" disabled={!active || busy}
          className="flex items-center gap-1.5 h-8 px-2.5 rounded-sm border border-border bg-surface-elevated hover:bg-white/5 transition-colors disabled:opacity-40 text-xs">
          <Export size={15} className="text-primary" /> Rapport
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-52">
        <DropdownMenuLabel className="text-[11px]">Rapport signé (chaîne de custody)</DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem data-testid="report-pdf" onClick={() => run("pdf")}>
          <FilePdf size={15} className="mr-2 text-signal-alert" /> PDF horodaté & signé
        </DropdownMenuItem>
        <DropdownMenuItem data-testid="report-csv" onClick={() => run("csv")}>
          <FileCsv size={15} className="mr-2 text-signal-active" /> CSV (preuve brute)
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function UserMenu() {
  const { user, logout, isAdmin } = useAuth();
  const nav = useNavigate();
  if (!user) return null;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button data-testid="user-menu-btn"
          className="flex items-center gap-1.5 h-8 px-2 rounded-sm border border-border bg-surface-elevated hover:bg-white/5 transition-colors">
          <UserCircle size={16} className="text-primary" />
          <span className="text-xs mono max-w-[120px] truncate">{user.name || user.email}</span>
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-56">
        <DropdownMenuLabel>
          <div className="mono text-[11px] truncate">{user.email}</div>
          <div className="text-[10px] text-muted-foreground">{ROLE_LABEL[user.role] || user.role}</div>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        {isAdmin && (
          <>
            <DropdownMenuItem data-testid="menu-users" onClick={() => nav("/users")}>
              <UserGear size={14} className="mr-2" /> Utilisateurs
            </DropdownMenuItem>
            <DropdownMenuItem data-testid="menu-audit" onClick={() => nav("/audit")}>
              <ClipboardText size={14} className="mr-2" /> Journal d'audit
            </DropdownMenuItem>
            <DropdownMenuSeparator />
          </>
        )}
        <DropdownMenuItem data-testid="menu-logout" onClick={logout} className="text-signal-alert focus:text-signal-alert">
          <SignOut size={14} className="mr-2" /> Se déconnecter
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function VersionBadge() {
  const { data } = useQuery({ queryKey: ["version"], queryFn: api.version, refetchInterval: 60000 });
  const back = data?.version;
  const stale = back && back !== APP_VERSION;
  return (
    <span data-testid="version-badge"
      title={stale
        ? `Interface v${APP_VERSION} / backend v${back} — une image Docker n'a pas été reconstruite :\n`
          + "docker compose build --no-cache frontend backend && docker compose up -d"
        : `Version ${APP_VERSION} (${BUILD_DATE})`}
      className={`text-[10px] mono px-1.5 py-1 rounded-sm border ${stale
        ? "border-signal-alert/50 bg-signal-alert/10 text-signal-alert"
        : "border-border bg-surface-elevated text-muted-foreground"}`}>
      {stale ? `MAJ requise · UI ${APP_VERSION} ≠ API ${back}` : `v${APP_VERSION}`}
    </span>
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
