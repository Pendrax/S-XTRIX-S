import React from "react";

export function EmptyState({ icon: Icon, code, title, description, action, testid }) {
  return (
    <div data-testid={testid || "empty-state"}
      className="flex flex-col items-center justify-center h-full w-full max-w-md mx-auto text-center p-6">
      {Icon && (
        <div className="w-16 h-16 rounded-full bg-surface border border-border flex items-center justify-center mb-6">
          <Icon size={30} className="text-muted-foreground" />
        </div>
      )}
      {code && (
        <span className="text-[10px] mono tracking-widest text-signal-alert bg-signal-alert/10 px-2 py-0.5 rounded-sm mb-3">
          {code}
        </span>
      )}
      <h3 className="text-lg font-medium text-foreground mb-2">{title}</h3>
      {description && <p className="text-sm text-muted-foreground leading-relaxed mb-6">{description}</p>}
      {action}
    </div>
  );
}
