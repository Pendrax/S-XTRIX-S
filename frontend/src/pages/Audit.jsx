import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Input } from "@/components/ui/input";
import { ScrollArea } from "@/components/ui/scroll-area";
import { ClipboardText } from "@phosphor-icons/react";
import { fmtDate } from "@/lib/format";

const ACTION_COLOR = (a) => {
  if (!a) return "#71717A";
  if (a.includes("fail") || a.includes("locked") || a.includes("delete")) return "#EF4444";
  if (a === "login" || a === "logout") return "#38BDF8";
  if (a.startsWith("user.") || a.includes("password")) return "#F59E0B";
  return "#84CC16";
};

export default function Audit() {
  const [filter, setFilter] = useState("");
  const { data } = useQuery({ queryKey: ["audit"], queryFn: () => api.auditLog({ limit: 500 }), refetchInterval: 5000 });
  const entries = (data?.entries || []).filter((e) => {
    if (!filter.trim()) return true;
    const q = filter.toLowerCase();
    return (e.action || "").toLowerCase().includes(q) || (e.actor || "").toLowerCase().includes(q) || (e.path || "").toLowerCase().includes(q);
  });

  return (
    <div className="flex flex-col h-full min-h-0" data-testid="audit-page">
      <div className="px-4 py-2.5 border-b border-border flex items-center gap-3 flex-wrap">
        <ClipboardText size={16} className="text-primary" />
        <span className="text-sm font-semibold">Journal d'audit</span>
        <span className="mono text-[11px] text-muted-foreground">{entries.length} entrée(s)</span>
        <Input data-testid="audit-filter" value={filter} onChange={(e) => setFilter(e.target.value)}
          placeholder="Filtrer (action / acteur / route)…" className="h-7 w-64 rounded-sm text-xs ml-auto" />
      </div>
      <ScrollArea className="flex-1">
        <div className="p-3">
          <table className="w-full text-left" data-testid="audit-table">
            <thead>
              <tr className="text-[10px] uppercase tracking-wider text-muted-foreground border-b border-border">
                <th className="py-1.5 px-2 font-medium">Horodatage</th>
                <th className="py-1.5 px-2 font-medium">Acteur</th>
                <th className="py-1.5 px-2 font-medium">Action</th>
                <th className="py-1.5 px-2 font-medium">Route</th>
                <th className="py-1.5 px-2 font-medium">IP</th>
              </tr>
            </thead>
            <tbody className="mono text-[11px]">
              {entries.map((e) => (
                <tr key={e.id} className="border-b border-border/40 hover:bg-white/5">
                  <td className="py-1 px-2 text-muted-foreground whitespace-nowrap">{fmtDate(e.iso)}</td>
                  <td className="py-1 px-2">{e.actor || "—"} {e.actor_role && <span className="text-[9px] text-muted-foreground">({e.actor_role})</span>}</td>
                  <td className="py-1 px-2"><span style={{ color: ACTION_COLOR(e.action) }}>{e.action}</span></td>
                  <td className="py-1 px-2 text-muted-foreground truncate max-w-[280px]">{e.method} {e.path}</td>
                  <td className="py-1 px-2 text-muted-foreground">{e.ip || "—"}</td>
                </tr>
              ))}
              {entries.length === 0 && (
                <tr><td colSpan={5} className="text-center py-10 text-muted-foreground text-xs">Aucune entrée</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </ScrollArea>
    </div>
  );
}
