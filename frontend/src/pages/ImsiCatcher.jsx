import React, { useState, useMemo } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { IdentificationCard, ArrowsClockwise, Trash, Detective, MagnifyingGlass } from "@phosphor-icons/react";
import { toast } from "sonner";

function fmtAgo(ts) {
  if (!ts) return "—";
  const s = Math.max(0, Math.floor(Date.now() / 1000 - ts));
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)}min`;
  return `${Math.floor(s / 3600)}h`;
}

export default function ImsiCatcher() {
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const { data } = useQuery({ queryKey: ["imsi"], queryFn: api.imsiList, refetchInterval: 2000 });

  const clearM = useMutation({
    mutationFn: api.imsiClear,
    onSuccess: () => { toast.info("Table IMSI/TMSI vidée"); qc.invalidateQueries({ queryKey: ["imsi"] }); },
  });

  const items = useMemo(() => data?.items || [], [data]);
  const stats = data?.stats || {};
  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return items;
    return items.filter((r) =>
      String(r.value).toLowerCase().includes(q) ||
      String(r.operator || "").toLowerCase().includes(q) ||
      String(r.plmn || "").includes(q));
  }, [items, search]);

  return (
    <div className="flex flex-col h-full min-h-0" data-testid="imsi-page">
      <div className="px-4 py-2.5 border-b border-border flex items-center gap-3 flex-wrap">
        <Detective size={16} className="text-signal-alert" />
        <span className="text-sm font-semibold">IMSI Catcher</span>
        <div className="flex items-center gap-4 mono text-[11px]" data-testid="imsi-stats">
          <span>{stats.total || 0} identité(s)</span>
          <span className="text-signal-active">{stats.imsi || 0} IMSI</span>
          <span className="text-signal-warning">{stats.tmsi || 0} TMSI</span>
          <span className="text-muted-foreground">{stats.paged || 0} paging captés</span>
        </div>
        <div className="ml-auto flex items-center gap-2">
          <div className="relative">
            <MagnifyingGlass size={13} className="absolute left-2 top-1/2 -translate-y-1/2 text-muted-foreground" />
            <Input data-testid="imsi-search" value={search} onChange={(e) => setSearch(e.target.value)}
              placeholder="IMSI / TMSI / opérateur…" className="h-7 w-56 pl-7 rounded-sm text-xs mono" />
          </div>
          <button data-testid="imsi-refresh" onClick={() => qc.invalidateQueries({ queryKey: ["imsi"] })}
            className="text-muted-foreground hover:text-foreground"><ArrowsClockwise size={15} /></button>
          <Button data-testid="imsi-clear" size="sm" variant="outline" onClick={() => clearM.mutate()}
            disabled={clearM.isPending || items.length === 0}
            className="h-7 gap-1.5 rounded-sm text-[11px] border-signal-alert/50 text-signal-alert">
            <Trash size={13} /> Vider
          </Button>
        </div>
      </div>

      <div className="px-4 py-2 border-b border-border">
        <p className="text-[11px] text-muted-foreground leading-snug">
          Identités <span className="font-semibold">IMSI / TMSI</span> réellement paginées sur le canal <span className="mono">CCCH/PCH</span> autour du récepteur,
          appariées à la cellule (LAC/CI/opérateur) du cache SI. Portage natif de <a href="https://github.com/TheEyeOfCyber/95M730c" target="_blank" rel="noreferrer" className="text-primary underline">95M730c</a> (sans Wireshark).
          Nécessite une capture GSM en direct (<span className="mono">grgsm_livemon</span> + ingestion, RTL-SDR local). Signalisation descendante uniquement — aucune interception active.
        </p>
      </div>

      <ScrollArea className="flex-1">
        <div className="min-w-[900px]">
          <div className="grid grid-cols-[40px_1.6fr_70px_60px_60px_80px_90px_1.2fr_60px_80px] gap-2 px-4 py-1.5 text-[9px] uppercase tracking-wider text-muted-foreground border-b border-border sticky top-0 bg-surface z-10">
            <span>#</span><span>Identité</span><span>Type</span><span>MCC</span><span>MNC</span><span>LAC</span><span>CI</span><span>Opérateur</span><span>ARFCN</span><span>Dernière</span>
          </div>
          {filtered.length === 0 ? (
            <div className="text-center py-16 text-muted-foreground" data-testid="imsi-empty">
              <IdentificationCard size={30} className="mx-auto mb-3 opacity-40" />
              <p className="text-sm">Aucune identité capturée</p>
              <p className="text-[11px] mt-1">Lancez <span className="mono">grgsm_livemon</span> avec l'ingestion (page Capture) pour peupler la table.</p>
            </div>
          ) : (
            filtered.map((r) => (
              <div key={r.value} data-testid={`imsi-row-${r.value}`}
                className="grid grid-cols-[40px_1.6fr_70px_60px_60px_80px_90px_1.2fr_60px_80px] gap-2 px-4 py-1.5 text-[11px] mono border-b border-border/40 hover:bg-white/5 items-center">
                <span className="text-muted-foreground">{r.id}</span>
                <span className="font-semibold text-foreground break-all">{r.value}</span>
                <span>
                  <span className={`px-1.5 py-0.5 rounded-sm text-[9px] border ${r.type === "imsi"
                    ? "border-signal-active/50 text-signal-active bg-signal-active/10"
                    : "border-signal-warning/50 text-signal-warning bg-signal-warning/10"}`}>
                    {(r.type || "").toUpperCase()}
                  </span>
                </span>
                <span>{r.mcc ?? "—"}</span>
                <span>{r.mnc ?? "—"}</span>
                <span>{r.lac ?? "—"}</span>
                <span>{r.cid ?? "—"}</span>
                <span className="text-muted-foreground truncate">{r.operator || "—"}</span>
                <span>{r.arfcn ?? "—"}</span>
                <span className="text-muted-foreground">{fmtAgo(r.last_ts)} <span className="opacity-50">·{r.count}</span></span>
              </div>
            ))
          )}
        </div>
      </ScrollArea>
    </div>
  );
}
