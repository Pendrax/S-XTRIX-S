import React from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { ShieldCheck, SealCheck, WarningOctagon, Fingerprint, Trash } from "@phosphor-icons/react";
import { toast } from "sonner";

const VERDICT = {
  ok: { label: "CONFORME", color: "#10B981" },
  suspect: { label: "SUSPECT", color: "#F97316" },
  clone: { label: "CLONE", color: "#EF4444" },
  offline: { label: "HORS LIGNE", color: "#71717A" },
};

export default function BtsGuardian() {
  const qc = useQueryClient();
  const { data: cellsData } = useQuery({ queryKey: ["guardian-cells"], queryFn: () => api.cells({ limit: 300 }), refetchInterval: 6000 });
  const { data: trustedData } = useQuery({ queryKey: ["guardian-trusted"], queryFn: api.guardianTrusted, refetchInterval: 6000 });
  const { data: ev } = useQuery({ queryKey: ["guardian-eval"], queryFn: api.guardianEvaluate, refetchInterval: 4000 });

  const cells = Array.isArray(cellsData) ? cellsData : (cellsData?.cells || []);
  const trusted = trustedData?.trusted || [];
  const trustedKeys = new Set(trusted.map((t) => t.cell_key));
  const findings = ev?.findings || [];
  const counts = ev?.counts || {};

  const trust = useMutation({
    mutationFn: (ck) => api.guardianTrust(ck),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["guardian-trusted"] }); qc.invalidateQueries({ queryKey: ["guardian-eval"] }); toast.success("Cellule marquée de confiance — empreinte figée"); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Impossible de marquer la cellule"),
  });
  const untrust = useMutation({
    mutationFn: (ck) => api.guardianUntrust(ck),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["guardian-trusted"] }); qc.invalidateQueries({ queryKey: ["guardian-eval"] }); toast.info("Cellule retirée de la liste de confiance"); },
  });

  return (
    <div className="flex h-full min-h-0" data-testid="guardian-page">
      <div className="w-96 shrink-0 border-r border-border flex flex-col" data-testid="guardian-cells-panel">
        <div className="px-4 h-11 shrink-0 flex items-center gap-2 border-b border-border">
          <Fingerprint size={14} className="text-primary" />
          <span className="text-[10px] uppercase tracking-widest mono text-muted-foreground">Cellules observées</span>
          <span className="ml-auto text-[10px] mono text-muted-foreground">{cells.length}</span>
        </div>
        <ScrollArea className="flex-1">
          <div className="divide-y divide-border/40" data-testid="guardian-cells">
            {cells.length === 0 ? (
              <div className="text-[11px] text-muted-foreground text-center py-12 px-4 leading-snug">
                Aucune cellule captée. Lancez une capture réelle (Live/Capture) — les cellules apparaîtront ici pour être marquées <b>de confiance</b>.
              </div>
            ) : cells.map((c) => {
              const isTrusted = trustedKeys.has(c.cell_key);
              return (
                <div key={c.cell_key} data-testid="guardian-cell-row" className="px-3 py-2 hover:bg-white/5">
                  <div className="flex items-center gap-2">
                    <span className="text-[11px] mono text-foreground truncate flex-1">{c.operator || "?"} · {c.cell_key}</span>
                    {isTrusted ? (
                      <span data-testid="guardian-trusted-badge" className="text-[9px] mono px-1.5 py-0.5 rounded-sm border border-signal-trusted/40 text-signal-trusted flex items-center gap-1"><SealCheck size={10} weight="fill" /> confiance</span>
                    ) : (
                      <Button data-testid="guardian-trust-btn" size="sm" variant="outline" className="h-6 px-2 rounded-sm text-[10px]" onClick={() => trust.mutate(c.cell_key)}>Confiance</Button>
                    )}
                  </div>
                  <div className="text-[10px] mono text-muted-foreground mt-0.5">ARFCN {c.arfcn ?? "?"} · {(c.broadcast?.cell_options_bcch?.ciphering) || "A5 ?"} · {c.avg_power != null ? `${Math.round(c.avg_power)} dBm` : "—"}</div>
                </div>
              );
            })}
          </div>
        </ScrollArea>
      </div>

      <div className="flex-1 flex flex-col min-w-0">
        <div className="px-4 py-2.5 border-b border-border flex items-center gap-3 flex-wrap">
          <ShieldCheck size={16} weight={counts.clone ? "fill" : "regular"} className={counts.clone ? "text-signal-alert" : "text-signal-trusted"} />
          <span className="text-sm font-semibold">BTS Guardian</span>
          <span className="text-[10px] mono text-muted-foreground">anti-clone · anti-spoof · 100 % passif</span>
          {counts.clone > 0 && (
            <span data-testid="guardian-alarm" className="text-[10px] mono px-1.5 py-0.5 rounded-sm border border-signal-alert/50 text-signal-alert bg-signal-alert/10 flex items-center gap-1">
              <WarningOctagon size={11} weight="fill" /> {counts.clone} clone(s) détecté(s)
            </span>
          )}
        </div>

        <div className="px-4 py-2 border-b border-border grid grid-cols-4 gap-2 text-center" data-testid="guardian-stats">
          <div className="border border-border rounded-sm py-1.5 bg-surface"><div className="mono text-lg font-bold text-signal-trusted">{ev?.trusted ?? 0}</div><div className="text-[10px] uppercase tracking-wider text-muted-foreground">De confiance</div></div>
          <div className="border border-border rounded-sm py-1.5 bg-surface"><div className="mono text-lg font-bold" style={{ color: VERDICT.ok.color }}>{counts.ok ?? 0}</div><div className="text-[10px] uppercase tracking-wider text-muted-foreground">Conformes</div></div>
          <div className="border border-border rounded-sm py-1.5 bg-surface"><div className="mono text-lg font-bold" style={{ color: VERDICT.suspect.color }}>{counts.suspect ?? 0}</div><div className="text-[10px] uppercase tracking-wider text-muted-foreground">Suspects</div></div>
          <div className="border border-border rounded-sm py-1.5 bg-surface"><div className="mono text-lg font-bold" style={{ color: VERDICT.clone.color }}>{counts.clone ?? 0}</div><div className="text-[10px] uppercase tracking-wider text-muted-foreground">Clones</div></div>
        </div>

        <ScrollArea className="flex-1">
          <div className="p-3 space-y-2" data-testid="guardian-findings">
            {findings.length === 0 ? (
              <div className="text-[12px] text-muted-foreground text-center py-16 px-6 leading-relaxed" data-testid="guardian-empty">
                <ShieldCheck size={30} className="mx-auto mb-3 opacity-50" />
                Aucune cellule sous surveillance. Marquez vos cellules légitimes <b>de confiance</b> (panneau gauche) : le guardian fige leur empreinte (ARFCN, hash SI, voisins, A5 attendu, puissance) et vous alerte au moindre signe de <b>clonage ou d'usurpation</b>.
              </div>
            ) : findings.map((f) => {
              const v = VERDICT[f.verdict] || VERDICT.offline;
              return (
                <div key={f.cell_key} data-testid="guardian-finding" className="border rounded-sm p-2.5" style={{ borderColor: v.color + "55", background: v.color + "0d" }}>
                  <div className="flex items-center gap-2">
                    <span data-testid="guardian-verdict" className="text-[10px] mono uppercase tracking-wide px-1.5 py-0.5 rounded-sm border" style={{ color: v.color, borderColor: v.color + "66" }}>{v.label}</span>
                    <span className="text-[12px] mono text-foreground">{f.operator || "?"} · CID {f.cell_id}</span>
                    <span className="text-[10px] mono text-muted-foreground">{f.cell_key}</span>
                    <span className="ml-auto flex items-center gap-2">
                      {f.score > 0 && <span className="text-[10px] mono" style={{ color: v.color }}>score {f.score}</span>}
                      <Button data-testid="guardian-untrust-btn" size="sm" variant="ghost" className="h-6 w-6 p-0 rounded-sm text-muted-foreground hover:text-signal-alert" onClick={() => untrust.mutate(f.cell_key)}><Trash size={13} /></Button>
                    </span>
                  </div>
                  <div className="text-[10px] mono text-muted-foreground mt-1 flex flex-wrap gap-x-3">
                    <span>ARFCN {f.trusted_arfcn ?? "?"}{f.current_arfcn != null && f.current_arfcn !== f.trusted_arfcn ? ` → ${f.current_arfcn}` : ""}</span>
                    <span>A5 {f.trusted_cipher ?? "?"}{f.current_cipher && f.current_cipher !== f.trusted_cipher ? ` → ${f.current_cipher}` : ""}</span>
                  </div>
                  {f.indicators?.length > 0 && (
                    <ul className="mt-1.5 space-y-0.5" data-testid="guardian-indicators">
                      {f.indicators.map((i, k) => (
                        <li key={i.code + k} className="text-[11px] flex items-center gap-1.5" style={{ color: i.severity === "critical" ? "#EF4444" : i.severity === "high" ? "#F97316" : "#F59E0B" }}>
                          <WarningOctagon size={11} weight="fill" /> {i.label}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              );
            })}
          </div>
        </ScrollArea>
      </div>
    </div>
  );
}
