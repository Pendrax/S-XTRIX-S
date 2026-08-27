import { useEffect, useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useSession } from "@/context/SessionContext";
import { toast } from "sonner";
import { playThreatAlert, playDowngradeAlert } from "@/lib/alerts";
import { THREAT_META } from "@/lib/format";

// Logic-only: watches the active session's threats and fires a sound + visual
// alert whenever a NEW critical/high Rogue BTS appears (e.g. after a S XTRIX S sync),
// and whenever unencrypted traffic (A5/0) is really observed on a captured ARFCN.
export function ThreatAlerts() {
  const { active } = useSession();
  const id = active?.id;
  const running = active?.status === "running";
  const seen = useRef(new Set());
  const primed = useRef(false);
  const a5Seen = useRef(new Set());
  const a5Primed = useRef(false);
  const predSeen = useRef(new Set());
  const predPrimed = useRef(false);

  const { data } = useQuery({
    queryKey: ["threats", id], queryFn: () => api.sessionThreats(id),
    enabled: !!id, refetchInterval: running ? 3000 : 8000,
  });

  const { data: capAlerts } = useQuery({
    queryKey: ["capture-alerts"], queryFn: api.captureAlerts, refetchInterval: 2500,
  });

  const { data: trkAlerts } = useQuery({
    queryKey: ["tracker-alerts"], queryFn: () => api.trackerAlerts(50), refetchInterval: 3000,
  });

  useEffect(() => {
    seen.current = new Set();
    primed.current = false;
  }, [id]);

  useEffect(() => {
    const list = capAlerts?.alerts || [];
    if (!a5Primed.current) {
      list.forEach((a) => a5Seen.current.add(a.id));
      a5Primed.current = true;
      return;
    }
    const fresh = list.filter((a) => !a5Seen.current.has(a.id));
    fresh.forEach((a) => {
      a5Seen.current.add(a.id);
      if (a.kind === "paging") {
        toast.warning(`⚠️ PAGING ANORMAL — ARFCN ${a.arfcn} : ${a.rate_per_min}/min`, {
          description: `${a.plmn || "PLMN ?"}${a.cid != null ? ` · CID ${a.cid}` : ""} — débit de paging suspect (possible IMSI-catcher / StingRay)`,
          duration: 12000,
        });
      } else if (a.downgrade) {
        toast.error(`🚨 BASCULE EN CLAIR — ${a.prev} → A5/0 sur ARFCN ${a.arfcn}`, {
          description: `${a.plmn || "PLMN ?"}${a.cid != null ? ` · CID ${a.cid}` : ""} · ${a.freq_mhz || "?"} MHz — une cellule chiffrée est repassée en clair (signature IMSI-catcher)`,
          duration: 16000,
        });
      } else {
        toast.error(`TRAFIC EN CLAIR — A5/0 sur ARFCN ${a.arfcn}`, {
          description: `${a.plmn || "PLMN ?"}${a.cid != null ? ` · CID ${a.cid}` : ""} · ${a.freq_mhz || "?"} MHz — aucun chiffrement annoncé par le réseau`,
          duration: 12000,
        });
      }
    });
    if (fresh.some((a) => a.downgrade)) playDowngradeAlert();
    else if (fresh.length) playThreatAlert();
  }, [capAlerts]);

  useEffect(() => {
    const list = trkAlerts?.alerts || [];
    if (!predPrimed.current) {
      list.forEach((a) => predSeen.current.add(a.id));
      predPrimed.current = true;
      return;
    }
    const fresh = list.filter((a) => !predSeen.current.has(a.id));
    fresh.forEach((a) => {
      predSeen.current.add(a.id);
      if (a.type === "gonio_auto") {
        toast.error(`📡 AUTO-GONIOMÉTRIE — ${a.track_label}`, {
          description: a.fix?.lat != null
            ? `Piste verrouillée CRITIQUE — source localisée ${a.fix.lat.toFixed(5)}, ${a.fix.lon.toFixed(5)} (KrakenSDR).`
            : `Piste verrouillée CRITIQUE — radiogoniométrie KrakenSDR déclenchée, en attente de relèvements.`,
          duration: 16000,
        });
      } else {
        const eta = a.eta_s != null ? ` — ETA ~${Math.round(a.eta_s)} s` : "";
        toast.error(`🎯 INTRUSION PRÉDITE — ${a.track_label}`, {
          description: `La piste verrouillée devrait entrer dans la zone « ${a.zone_name} »${eta}. Interception recommandée.`,
          duration: 16000,
        });
      }
    });
    if (fresh.length) playDowngradeAlert();
  }, [trkAlerts]);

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
