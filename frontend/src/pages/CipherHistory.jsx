import React, { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useSession } from "@/context/SessionContext";
import { cipherColor, fmtTime, fmtDate } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { ScrollArea } from "@/components/ui/scroll-area";
import { LockKeyOpen, LockKey, ArrowBendDownRight, ArrowsClockwise, Trash, WarningOctagon } from "@phosphor-icons/react";
import { toast } from "sonner";

function CipherBadge({ c }) {
  const open = c === "A5/0";
  return (
    <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-sm text-[10px] mono border"
      style={{ color: cipherColor(c), borderColor: cipherColor(c) + "66" }}>
      {open ? <LockKeyOpen size={11} weight="fill" /> : <LockKey size={11} />}
      {c || "—"}
    </span>
  );
}

function Frise({ cell }) {
  return (
    <div className="flex items-stretch gap-0 overflow-x-auto pb-1" data-testid={`cipher-frise-${cell.key}`}>
      {cell.entries.map((e, i) => (
        <div key={i} className="flex items-center shrink-0" data-testid={`cipher-entry-${cell.key}-${i}`}>
          {i > 0 && <div className="w-6 h-px" style={{ backgroundColor: cipherColor(e.ciphering) + "55" }} />}
          <div className="flex flex-col items-center min-w-[62px]" title={`${e.ciphering} · ${fmtDate(e.iso)}${e.downgrade ? " · BASCULE" : ""}`}>
            <span className="text-[9px] mono" style={{ color: cipherColor(e.ciphering) }}>{e.ciphering}</span>
            <div className="relative my-0.5">
              <span className="block w-3 h-3 rounded-full" style={{ backgroundColor: cipherColor(e.ciphering) }} />
              {e.downgrade && (
                <span className="absolute -inset-1 rounded-full border-2 animate-pulse" style={{ borderColor: "#EF4444" }} />
              )}
            </div>
            <span className="text-[8px] mono text-muted-foreground">{fmtTime(e.iso)}</span>
            {e.downgrade && <ArrowBendDownRight size={10} className="text-signal-alert" />}
          </div>
        </div>
      ))}
    </div>
  );
}

function CellRow({ cell }) {
  return (
    <div data-testid={`cipher-cell-${cell.key}`}
      className={`border rounded-sm p-3 space-y-2 ${cell.downgraded
        ? "border-signal-alert/50 bg-signal-alert/5" : "border-border bg-surface"}`}>
      <div className="flex items-center gap-2 flex-wrap">
        <span className="text-xs font-semibold">{cell.operator || cell.plmn || "Opérateur inconnu"}</span>
        <span className="mono text-[10px] text-muted-foreground">
          {cell.plmn ? `PLMN ${cell.plmn}` : ""} {cell.cid != null ? `· CID ${cell.cid}` : ""}
          {cell.arfcn != null ? ` · ARFCN ${cell.arfcn}` : ""}
          {cell.freq_mhz ? ` · ${cell.freq_mhz} MHz` : ""}
        </span>
        <div className="ml-auto flex items-center gap-2">
          {cell.downgraded && (
            <span data-testid={`cipher-downgrade-${cell.key}`}
              className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-sm text-[10px] mono border border-signal-alert text-signal-alert bg-signal-alert/10">
              <WarningOctagon size={11} weight="fill" /> BASCULE → A5/0
            </span>
          )}
          <span className="text-[9px] uppercase tracking-wider text-muted-foreground">actuel</span>
          <CipherBadge c={cell.current} />
        </div>
      </div>
      <Frise cell={cell} />
      <div className="text-[10px] mono text-muted-foreground">
        {cell.changes} changement(s) · vu {cell.ciphers.join(" → ")}
      </div>
    </div>
  );
}

export default function CipherHistory() {
  const { active } = useSession();
  const qc = useQueryClient();
  const [sessionOnly, setSessionOnly] = useState(false);
  const sid = sessionOnly ? active?.id : undefined;

  const { data, isLoading } = useQuery({
    queryKey: ["cipher-timeline", sid || "all"],
    queryFn: () => api.cipherTimeline(sid),
    refetchInterval: 4000,
  });
  const clearM = useMutation({
    mutationFn: () => api.cipherClear(sid),
    onSuccess: (r) => { toast.info(`${r.deleted} entrée(s) supprimée(s)`); qc.invalidateQueries({ queryKey: ["cipher-timeline"] }); },
  });

  const cells = data?.cells || [];
  const stats = data?.stats || {};

  return (
    <div className="flex flex-col h-full min-h-0" data-testid="cipher-history">
      <div className="px-4 py-2.5 border-b border-border flex items-center gap-4 flex-wrap">
        <div className="flex items-center gap-2">
          <LockKeyOpen size={16} className="text-signal-alert" />
          <span className="text-sm font-semibold">Historique du chiffrement</span>
        </div>
        <div className="flex items-center gap-4 mono text-[11px]" data-testid="cipher-stats">
          <span>{stats.cells || 0} cellule(s)</span>
          <span className="text-signal-alert">{stats.downgraded || 0} bascule(s)</span>
          <span className="text-signal-alert">{stats.a50 || 0} en A5/0</span>
          <span className="text-signal-trusted">{stats.encrypted || 0} chiffrée(s)</span>
        </div>
        <label className="flex items-center gap-2 text-[11px] text-muted-foreground cursor-pointer ml-auto">
          <Switch checked={sessionOnly} onCheckedChange={setSessionOnly} data-testid="cipher-session-toggle" disabled={!active} />
          Session active uniquement
        </label>
        <button data-testid="cipher-refresh" onClick={() => qc.invalidateQueries({ queryKey: ["cipher-timeline"] })}
          className="text-muted-foreground hover:text-foreground"><ArrowsClockwise size={15} /></button>
        <Button data-testid="cipher-clear" size="sm" variant="outline" onClick={() => clearM.mutate()}
          disabled={clearM.isPending || cells.length === 0}
          className="h-7 gap-1.5 rounded-sm text-[11px] border-signal-alert/50 text-signal-alert">
          <Trash size={13} /> Vider
        </Button>
      </div>

      <ScrollArea className="flex-1">
        <div className="p-4 space-y-2 max-w-5xl">
          <p className="text-[11px] text-muted-foreground leading-snug mb-1">
            Frise du chiffrement A5 réellement observé par cellule (source : Cipher Mode Command sur SDCCH).
            Une <span className="text-signal-alert font-semibold">bascule vers A5/0</span> (trafic en clair) sur une cellule
            auparavant chiffrée est la signature classique d'un IMSI-catcher.
          </p>
          {isLoading && cells.length === 0 && (
            <div className="text-xs text-muted-foreground text-center py-10">Chargement…</div>
          )}
          {!isLoading && cells.length === 0 && (
            <div className="text-center py-16 text-muted-foreground" data-testid="cipher-empty">
              <LockKey size={30} className="mx-auto mb-3 opacity-40" />
              <p className="text-sm">Aucun chiffrement observé pour l'instant</p>
              <p className="text-[11px] mt-1 max-w-md mx-auto leading-snug">
                Le chiffrement A5 n'est jamais diffusé sur le BCCH : lancez une <span className="mono">capture SDCCH</span>
                {" "}(page Capture) ou un balayage automatique avec « capture SDCCH auto » pour l'observer.
              </p>
            </div>
          )}
          {cells.map((c) => <CellRow key={c.key} cell={c} />)}
        </div>
      </ScrollArea>
    </div>
  );
}
