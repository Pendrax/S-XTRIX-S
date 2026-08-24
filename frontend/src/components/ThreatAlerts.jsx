import { useEffect, useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useSession } from "@/context/SessionContext";
import { toast } from "sonner";
import { playThreatAlert } from "@/lib/alerts";
import { THREAT_META } from "@/lib/format";

// Logic-only: watches the active session's threats and fires a sound + visual
// alert whenever a NEW critical/high Rogue BTS appears (e.g. after a S XTRIX S sync).
export function ThreatAlerts() {
  const { active } = useSession();
  const id = active?.id;
  const running = active?.status === "running";
  const seen = useRef(new Set());
  const primed = useRef(false);

  const { data } = useQuery({
    queryKey: ["threats", id], queryFn: () => api.sessionThreats(id),
    enabled: !!id, refetchInterval: running ? 3000 : 8000,
  });

  useEffect(() => {
    seen.current = new Set();
    primed.current = false;
  }, [id]);

  useEffect(() => {
    if (!data?.threats) return;
    const highs = data.threats.filter((t) => t.level === "critique" || t.level === "eleve");
    if (!primed.current) {
      // Record existing high threats on first load so we don't alert retroactively.
      highs.forEach((t) => seen.current.add(t.cell_key));
      primed.current = true;
      return;
    }
    const fresh = highs.filter((t) => !seen.current.has(t.cell_key));
    fresh.forEach((t) => {
      seen.current.add(t.cell_key);
      const m = THREAT_META[t.level];
      toast.error(`⚠ Rogue BTS ${m.label} — ${t.operator} CID ${t.cell_id} (score ${t.score})`, {
        description: t.recommendation,
        duration: 9000,
      });
    });
    if (fresh.length) playThreatAlert();
  }, [data]);

  return null;
}
