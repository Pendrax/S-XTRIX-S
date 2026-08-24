import React from "react";
import { NewSessionDialog } from "@/components/NewSessionDialog";
import { Broadcast } from "@phosphor-icons/react";

export function StatCard({ label, value, unit, color, testid }) {
  return (
    <div className="flex flex-col justify-between border border-border bg-surface rounded-sm px-3 py-2 min-w-0" data-testid={testid}>
      <span className="text-[10px] uppercase tracking-wider text-muted-foreground truncate">{label}</span>
      <span className="text-xl font-semibold mono leading-tight" style={color ? { color } : {}}>
        {value}
        {unit && <span className="text-xs text-muted-foreground ml-1">{unit}</span>}
      </span>
    </div>
  );
}

export function EmptyState({ message = "Aucune session active", hint = "Créez une session de scan pour commencer" }) {
  return (
    <div className="flex flex-col items-center justify-center h-full text-center gap-4 px-6">
      <div className="w-16 h-16 rounded-sm border border-border bg-surface flex items-center justify-center">
        <Broadcast size={30} weight="duotone" className="text-muted-foreground" />
      </div>
      <div>
        <p className="text-sm font-medium">{message}</p>
        <p className="text-xs text-muted-foreground mt-1">{hint}</p>
      </div>
      <NewSessionDialog />
    </div>
  );
}

export function Panel({ title, children, className = "", right }) {
  return (
    <div className={`flex flex-col border border-border bg-surface rounded-sm overflow-hidden ${className}`}>
      {title && (
        <div className="px-3 py-2 border-b border-border flex items-center justify-between shrink-0">
          <span className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">{title}</span>
          {right}
        </div>
      )}
      <div className="flex-1 min-h-0">{children}</div>
    </div>
  );
}
