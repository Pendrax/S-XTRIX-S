import React from "react";
import { EVENT_META, fmtTime } from "@/lib/format";
import * as Phosphor from "@phosphor-icons/react";
import { ScrollArea } from "@/components/ui/scroll-area";

export function Timeline({ events = [], onSelect }) {
  return (
    <div className="flex flex-col h-full">
      <div className="px-3 py-2 border-b border-border flex items-center justify-between shrink-0">
        <span className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">Timeline</span>
        <span className="text-xs mono text-muted-foreground">{events.length} évt</span>
      </div>
      <ScrollArea className="flex-1">
        <div className="p-3">
          {events.length === 0 && (
            <div className="text-xs text-muted-foreground py-8 text-center">Aucun événement</div>
          )}
          <div className="relative">
            {events.length > 0 && <div className="absolute left-[7px] top-1 bottom-1 w-px bg-border" />}
            {events.map((e) => {
              const meta = EVENT_META[e.type] || { label: e.type, color: "#A1A1AA", icon: "Circle" };
              const Icon = Phosphor[meta.icon] || Phosphor.Circle;
              return (
                <button
                  key={e.id}
                  data-testid={`timeline-event-${e.id}`}
                  onClick={() => onSelect && onSelect(e)}
                  className="relative flex gap-3 pl-0 pb-3 w-full text-left group"
                >
                  <span className="relative z-10 w-4 h-4 rounded-full border-2 shrink-0 mt-0.5 bg-background"
                    style={{ borderColor: meta.color }} />
                  <div className="min-w-0 flex-1 group-hover:bg-white/5 rounded-sm px-2 py-1 -mt-1 transition-colors">
                    <div className="flex items-center gap-2">
                      <Icon size={13} style={{ color: meta.color }} />
                      <span className="text-xs font-medium" style={{ color: meta.color }}>{meta.label}</span>
                      <span className="text-[10px] mono text-muted-foreground ml-auto">{fmtTime(e.timestamp)}</span>
                    </div>
                    <p className="text-xs text-foreground/80 mt-0.5 truncate">{e.message}</p>
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      </ScrollArea>
    </div>
  );
}
