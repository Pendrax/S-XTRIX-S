import React, { useEffect, useRef } from "react";
import { powerColor, operatorColor, fmtTime } from "@/lib/format";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Trash } from "@phosphor-icons/react";

export function LiveConsole({ observations = [], running, onClear, source }) {
  const endRef = useRef(null);
  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "auto" });
  }, [observations.length]);

  return (
    <div className="flex flex-col h-full">
      <div className="px-3 py-2 border-b border-border flex items-center justify-between shrink-0">
        <span className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">Live Signal Console</span>
        <div className="flex items-center gap-3">
          {onClear && (
            <button data-testid="clear-console-btn" onClick={onClear} title="Vider la console"
              className="flex items-center gap-1 text-[11px] text-muted-foreground hover:text-signal-alert transition-colors">
              <Trash size={13} /> Vider
            </button>
          )}
          <span className="flex items-center gap-1.5 text-xs mono">
            <span className={`w-2 h-2 rounded-full ${running ? "bg-signal-alert animate-pulse-dot" : "bg-muted-foreground"}`} />
            <span className={running ? "text-signal-alert" : "text-muted-foreground"}>{running ? "REC" : "IDLE"}</span>
          </span>
        </div>
      </div>
      <ScrollArea className="flex-1">
        <div className="p-2 mono text-xs leading-relaxed" data-testid="live-console">
          {observations.length === 0 && (
            <div className="text-muted-foreground py-8 text-center">
              {running ? "En attente de trames…"
                : (source || "Démarrez la session (scan RTL-SDR) ou lancez grgsm_livemon avec l'ingestion activée")}
            </div>
          )}
          {observations.map((o) => (
            <div key={o.id} className="flex gap-2 hover:bg-white/5 px-1 py-0.5 rounded-sm whitespace-nowrap">
              <span className="text-muted-foreground">{fmtTime(o.timestamp)}</span>
              <span className="text-signal-active">ARFCN {String(o.arfcn).padStart(3, "0")}</span>
              <span className="text-foreground/60">{o.frequency_mhz}MHz</span>
              <span style={{ color: powerColor(o.power_dbm) }}>
                {o.power_dbm != null ? `${o.power_dbm}dBm` : "niveau n/o"}
              </span>
              <span className="text-foreground/50">CID {o.cell_id}</span>
              <span className="text-foreground/50">LAC {o.lac}</span>
              <span style={{ color: operatorColor(o.operator) }}>{o.operator}</span>
            </div>
          ))}
          <div ref={endRef} />
        </div>
      </ScrollArea>
    </div>
  );
}
