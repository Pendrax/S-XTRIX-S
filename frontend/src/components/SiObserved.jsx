import React from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Broadcast, Lock, LockOpen, Warning } from "@phosphor-icons/react";

const Cipher = ({ value }) => {
  if (!value) return <span className="text-muted-foreground">non observé</span>;
  const open = value === "A5/0";
  return (
    <span className="flex items-center gap-1" style={{ color: open ? "#EF4444" : "#10B981" }}>
      {open ? <LockOpen size={11} weight="fill" /> : <Lock size={11} weight="fill" />}{value}
    </span>
  );
};

export const SiObserved = () => {
  const { data } = useQuery({ queryKey: ["capture-si"], queryFn: api.captureSi, refetchInterval: 3000 });
  const rows = data?.arfcns || [];

  return (
    <div className="lg:col-span-2 border border-border bg-surface rounded-sm" data-testid="si-observed">
      <div className="px-3 py-2 border-b border-border flex items-center gap-2">
        <Broadcast size={15} className="text-signal-active" />
        <span className="text-xs font-semibold uppercase tracking-wide">Paramètres SI observés — voisins & chiffrement</span>
        <span className="ml-auto text-[10px] mono text-muted-foreground">{rows.length} ARFCN</span>
      </div>
      {rows.length === 0 ? (
        <p className="text-[11px] text-muted-foreground px-3 py-6 text-center leading-relaxed">
          Rien encore décodé. Les listes de voisins (BA list) viennent des trames <b>SI2 / SI2bis / SI2ter</b>,
          les paramètres de cellule des <b>SI3 / SI4</b>. Le chiffrement <b>A5</b> n'est jamais diffusé sur le BCCH :
          il n'apparaît que si une trame <b>Cipher Mode Command</b> (SDCCH) est capturée.
        </p>
      ) : (
        <>
          <div className="grid grid-cols-[60px_78px_86px_1fr_86px_82px_74px] gap-2 px-3 py-1.5 text-[10px] uppercase tracking-wide text-muted-foreground border-b border-border/60">
            <span>ARFCN</span><span>PLMN</span><span>CID</span><span>Voisins (BA list)</span>
            <span>Chiffrement</span><span>CRO / T3212</span><span>SI vues</span>
          </div>
          <ScrollArea className="max-h-64">
            <div className="divide-y divide-border/40">
              {rows.map((r) => (
                <div key={r.arfcn} data-testid={`si-arfcn-${r.arfcn}`}
                  className="grid grid-cols-[60px_78px_86px_1fr_86px_82px_74px] gap-2 px-3 py-1.5 text-[10px] mono hover:bg-white/5">
                  <span className="text-signal-active">{r.arfcn}</span>
                  <span>{r.plmn || "—"}</span>
                  <span className="flex items-center gap-1">
                    {r.cid ?? "—"}
                    {r.cell_barred && <Warning size={11} className="text-signal-alert" title="Cellule barrée" />}
                  </span>
                  <span className="text-foreground/80 truncate" title={(r.neighbours || []).join(", ")}>
                    {r.neighbours?.length
                      ? `${r.neighbours.length} : ${r.neighbours.slice(0, 12).join(", ")}${r.neighbours.length > 12 ? "…" : ""} (${r.neighbour_format})`
                      : <span className="text-muted-foreground">non observés</span>}
                  </span>
                  <Cipher value={r.ciphering} />
                  <span className="text-muted-foreground">
                    {r.cell_reselect_offset_db != null ? `${r.cell_reselect_offset_db}dB` : "—"}
                    {" / "}{r.t3212_s != null ? `${r.t3212_s}s` : "—"}
                  </span>
                  <span className="text-muted-foreground truncate" title={(r.si_seen || []).join(", ")}>
                    {(r.si_seen || []).map((s) => s.replace("System Information Type ", "SI")).join(" ") || "—"}
                  </span>
                </div>
              ))}
            </div>
          </ScrollArea>
        </>
      )}
    </div>
  );
};
