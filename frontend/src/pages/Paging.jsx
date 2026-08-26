import React, { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Broadcast, WarningOctagon, ArrowsClockwise, Trash } from "@phosphor-icons/react";
import { toast } from "sonner";

export default function Paging() {
  const qc = useQueryClient();
  const [thr, setThr] = useState("");
  const { data } = useQuery({ queryKey: ["paging"], queryFn: api.paging, refetchInterval: 2000 });

  const thrM = useMutation({
    mutationFn: () => api.pagingThreshold(Number(thr)),
    onSuccess: () => { toast.success("Seuil mis à jour"); setThr(""); qc.invalidateQueries({ queryKey: ["paging"] }); },
  });
  const clearM = useMutation({
    mutationFn: api.pagingClear,
    onSuccess: () => { toast.info("Compteurs de paging remis à zéro"); qc.invalidateQueries({ queryKey: ["paging"] }); },
  });

  const cells = data?.cells || [];
  const threshold = data?.threshold_per_min ?? 120;

  return (
    <div className="flex flex-col h-full min-h-0" data-testid="paging-page">
      <div className="px-4 py-2.5 border-b border-border flex items-center gap-3 flex-wrap">
        <Broadcast size={16} className="text-primary" />
        <span className="text-sm font-semibold">Détecteur de paging</span>
        <div className="flex items-center gap-4 mono text-[11px]" data-testid="paging-stats">
          <span>{cells.length} cellule(s)</span>
          <span className="text-signal-alert">{data?.flagged || 0} suspecte(s)</span>
          <span className="text-muted-foreground">{data?.total_paging || 0} paging (total)</span>
          <span className="text-muted-foreground">seuil {threshold}/min · fenêtre {data?.window_s || 60}s</span>
        </div>
        <div className="ml-auto flex items-center gap-2">
          <Input data-testid="paging-threshold" value={thr} onChange={(e) => setThr(e.target.value)}
            placeholder={`${threshold}`} className="h-7 w-20 rounded-sm text-xs mono" />
          <Button data-testid="paging-threshold-btn" size="sm" variant="outline" onClick={() => thrM.mutate()}
            disabled={!thr || thrM.isPending} className="h-7 rounded-sm text-[11px]">Seuil/min</Button>
          <button data-testid="paging-refresh" onClick={() => qc.invalidateQueries({ queryKey: ["paging"] })}
            className="text-muted-foreground hover:text-foreground"><ArrowsClockwise size={15} /></button>
          <Button data-testid="paging-clear" size="sm" variant="outline" onClick={() => clearM.mutate()}
            disabled={clearM.isPending || cells.length === 0}
            className="h-7 gap-1.5 rounded-sm text-[11px] border-signal-alert/50 text-signal-alert">
            <Trash size={13} /> RàZ
          </Button>
        </div>
      </div>
      <ScrollArea className="flex-1">
        <div className="p-4 space-y-2 max-w-4xl">
          <p className="text-[11px] text-muted-foreground leading-snug mb-1">
            Compte les vraies requêtes de <span className="mono">Paging</span> par cellule (canal CCCH/PCH, GSMTAP).
            Un débit <span className="text-signal-alert font-semibold">anormalement élevé</span> peut trahir un
            IMSI-catcher forçant les téléphones à se réidentifier. Nécessite une capture live (RTL-SDR local).
          </p>
          {cells.length === 0 ? (
            <div className="text-center py-16 text-muted-foreground" data-testid="paging-empty">
              <Broadcast size={30} className="mx-auto mb-3 opacity-40" />
              <p className="text-sm">Aucune requête de paging observée</p>
              <p className="text-[11px] mt-1">Lancez une capture / un scan live pour alimenter le compteur.</p>
            </div>
          ) : (
            cells.map((c) => (
              <div key={c.arfcn} data-testid={`paging-cell-${c.arfcn}`}
                className={`border rounded-sm p-3 flex items-center gap-3 flex-wrap ${c.flagged
                  ? "border-signal-alert/50 bg-signal-alert/5" : "border-border bg-surface"}`}>
                <span className="mono text-xs">ARFCN {c.arfcn}</span>
                <span className="mono text-[11px] text-muted-foreground">
                  {c.plmn ? `PLMN ${c.plmn}` : ""} {c.cid != null ? `· CID ${c.cid}` : ""}
                </span>
                <div className="ml-auto flex items-center gap-4">
                  <div className="text-right">
                    <div className={`mono text-lg font-bold ${c.flagged ? "text-signal-alert" : "text-foreground"}`}>
                      {c.rate_per_min}<span className="text-[10px] text-muted-foreground font-normal">/min</span>
                    </div>
                    <div className="text-[9px] text-muted-foreground mono">{c.total} au total</div>
                  </div>
                  {/* rate bar relative to threshold */}
                  <div className="w-40 h-2 bg-surface-elevated rounded-sm overflow-hidden hidden sm:block">
                    <div className="h-full transition-all" style={{
                      width: `${Math.min(100, (c.rate_per_min / (threshold * 1.5)) * 100)}%`,
                      backgroundColor: c.flagged ? "#EF4444" : "#38BDF8",
                    }} />
                  </div>
                  {c.flagged && (
                    <span data-testid={`paging-flag-${c.arfcn}`}
                      className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-sm text-[10px] mono border border-signal-alert text-signal-alert bg-signal-alert/10">
                      <WarningOctagon size={11} weight="fill" /> SUSPECT
                    </span>
                  )}
                </div>
              </div>
            ))
          )}
        </div>
      </ScrollArea>
    </div>
  );
}
