import React from "react";
import { useQuery, useMutation } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Stethoscope, CheckCircle, XCircle, Copy, Waveform } from "@phosphor-icons/react";
import { copyToClipboard } from "@/lib/format";
import { toast } from "sonner";

const Row = ({ c }) => (
  <details className="border border-border/60 rounded-sm" data-testid={`diag-${c.key}`}>
    <summary className="flex items-center gap-2 px-2 py-1.5 cursor-pointer hover:bg-white/5">
      {c.ok ? <CheckCircle size={14} className="text-signal-trusted shrink-0" weight="fill" />
        : <XCircle size={14} className="text-signal-alert shrink-0" weight="fill" />}
      <span className="text-[11px] font-medium">{c.label}</span>
      <span className="text-[10px] mono text-muted-foreground truncate ml-auto">{c.summary}</span>
    </summary>
    <pre className="mono text-[10px] text-muted-foreground whitespace-pre-wrap break-all px-2 py-2 bg-black/40 border-t border-border/60 max-h-56 overflow-auto">
      {c.raw}
    </pre>
  </details>
);

export const RadioDiagnostics = ({ sessionId }) => {
  const diagM = useMutation({
    mutationFn: api.radioDiagnostics,
    onError: (e) => toast.error(e?.response?.data?.detail || "Diagnostic impossible"),
  });
  const d = diagM.data;

  const { data: scan } = useQuery({
    queryKey: ["scan-diag", sessionId], queryFn: () => api.scanDiag(sessionId),
    enabled: !!sessionId, refetchInterval: 5000,
  });
  const bands = scan?.bands || {};

  return (
    <div className="lg:col-span-2 border border-border bg-surface rounded-sm" data-testid="radio-diagnostics">
      <div className="px-3 py-2 border-b border-border flex items-center gap-2">
        <Stethoscope size={15} className="text-primary" />
        <span className="text-xs font-semibold uppercase tracking-wide">Diagnostic radio (RTL-SDR / gr-gsm)</span>
        {d && <span className="text-[10px] mono ml-auto" style={{ color: d.ok ? "#10B981" : "#EF4444" }}>
          {d.ok ? "chaîne radio OK" : `${d.checks.filter((c) => !c.ok).length} problème(s)`}
        </span>}
      </div>
      <div className="p-3 space-y-2">
        <div className="flex items-center gap-2">
          <Button data-testid="run-diag-btn" size="sm" onClick={() => diagM.mutate()} disabled={diagM.isPending}
            className="h-8 gap-1.5 rounded-sm">
            <Stethoscope size={14} /> {diagM.isPending ? "Analyse en cours…" : "Lancer le diagnostic"}
          </Button>
          {d && (
            <Button data-testid="copy-diag-btn" size="sm" variant="outline" className="h-8 gap-1.5 rounded-sm border-border"
              onClick={async () => {
                const txt = d.checks.map((c) => `### ${c.label} — ${c.ok ? "OK" : "ÉCHEC"} (${c.summary})\n${c.raw}`).join("\n\n")
                  + (d.hints.length ? `\n\n### Pistes\n- ${d.hints.join("\n- ")}` : "");
                const ok = await copyToClipboard(txt);
                toast[ok ? "success" : "error"](ok ? "Rapport copié" : "Copie impossible");
              }}>
              <Copy size={14} /> Copier le rapport
            </Button>
          )}
          <span className="text-[10px] mono text-muted-foreground">
            {diagM.isPending ? "exécution des vraies commandes (rtl_test, grgsm_scanner…)" : "exécute rtl_test, lsusb, grgsm_scanner et affiche la sortie brute"}
          </span>
        </div>

        {!d && !diagM.isPending && (
          <p className="text-[11px] text-muted-foreground">
            Aucun résultat pour l'instant — lancez le diagnostic pour savoir précisément pourquoi la clé
            ou <span className="mono">grgsm_livemon</span> ne démarre pas.
          </p>
        )}

        {d && <div className="space-y-1.5">{d.checks.map((c) => <Row key={c.key} c={c} />)}</div>}

        {d?.hints?.length > 0 && (
          <div className="text-[11px] text-signal-alert bg-signal-alert/10 border border-signal-alert/30 rounded-sm px-2 py-2 space-y-1"
            data-testid="diag-hints">
            {d.hints.map((h) => <div key={h}>→ {h}</div>)}
          </div>
        )}

        {Object.keys(bands).length > 0 && (
          <div className="pt-1" data-testid="scan-diag">
            <div className="flex items-center gap-2 mb-1.5">
              <Waveform size={14} className="text-signal-active" />
              <span className="text-[11px] font-medium">Dernier balayage grgsm_scanner</span>
              <span className="text-[10px] mono text-muted-foreground">{scan?.ts} · {scan?.running ? "session active" : "session arrêtée"}</span>
            </div>
            <div className="space-y-1.5">
              {Object.entries(bands).map(([band, b]) => (
                <Row key={band} c={{
                  key: `band-${band}`, label: `Bande ${band}`, ok: b.cells_parsed > 0,
                  summary: `${b.cells_parsed} cellule(s) · code ${b.returncode} · ${b.raw_lines?.length || 0} ligne(s) brutes`,
                  raw: `$ ${b.cmd}\n\n--- stdout ---\n${(b.raw_lines || []).join("\n") || "(aucune ligne)"}\n\n--- stderr ---\n${b.stderr_tail || "(vide)"}`,
                }} />
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
