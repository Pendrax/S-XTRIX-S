export const OPERATOR_COLORS = {
  "Orange": "#F97316",
  "SFR": "#EF4444",
  "Free Mobile": "#6366F1",
  "Bouygues Telecom": "#06B6D4",
};

export function operatorColor(name) {
  return OPERATOR_COLORS[name] || "#A1A1AA";
}

export function confidenceColor(c) {
  if (c >= 0.7) return "#10B981";
  if (c >= 0.4) return "#F59E0B";
  return "#EF4444";
}

export function confidenceLabel(c) {
  if (c >= 0.7) return "Élevée";
  if (c >= 0.4) return "Moyenne";
  return "Indicative";
}

export const EVENT_META = {
  new_cell: { label: "Nouvelle cellule", color: "#F59E0B", icon: "PlusCircle" },
  arfcn_change: { label: "Changement ARFCN", color: "#06B6D4", icon: "ArrowsClockwise" },
  power_shift: { label: "Variation puissance", color: "#A78BFA", icon: "WaveSine" },
  lost: { label: "Perte cellule", color: "#EF4444", icon: "WifiSlash" },
  reappear: { label: "Réapparition", color: "#10B981", icon: "WifiHigh" },
  duplicate_merged: { label: "Doublon fusionné", color: "#71717A", icon: "Copy" },
};

export function powerColor(dbm) {
  if (dbm == null) return "#71717A";
  if (dbm >= -70) return "#10B981";
  if (dbm >= -90) return "#F59E0B";
  return "#EF4444";
}

// Niveau non observé : jamais remplacé par une valeur inventée.
export function fmtDbm(v, suffix = " dBm") {
  return v == null ? "n/o" : `${v}${suffix}`;
}

export const SECURITY_META = {
  trusted: { label: "Fiable", color: "#10B981" },
  suspect: { label: "Suspecte", color: "#F59E0B" },
  rogue: { label: "Rogue / inconnue", color: "#EF4444" },
  indetermine: { label: "Indéterminée", color: "#71717A" },
};
export function securityColor(s) {
  return (SECURITY_META[s] || SECURITY_META.indetermine).color;
}

export const THREAT_META = {
  critique: { label: "Critique", color: "#EF4444" },
  eleve: { label: "Élevé", color: "#F97316" },
  moyen: { label: "Moyen", color: "#F59E0B" },
  faible: { label: "Faible", color: "#84CC16" },
  aucun: { label: "Aucun", color: "#10B981" },
};
export function threatColor(level) {
  return (THREAT_META[level] || THREAT_META.aucun).color;
}

export function reliabilityColor(r) {
  if (r >= 75) return "#10B981";
  if (r >= 45) return "#F59E0B";
  return "#EF4444";
}
export function reliabilityLabel(r) {
  if (r >= 75) return "Élevée";
  if (r >= 45) return "Moyenne";
  return "Faible";
}
export const SEVERITY_COLOR = { critical: "#EF4444", warning: "#F59E0B", info: "#71717A" };

export function cipherColor(c) {
  if (!c) return "#71717A";
  if (c === "A5/0") return "#EF4444";      // no encryption — worst
  if (c === "A5/1") return "#F59E0B";      // weak
  if (c === "A5/2") return "#F97316";      // export-weakened
  if (c === "A5/3") return "#10B981";      // strong
  return "#84CC16";                        // A5/4+ (rare)
}

export function fmtTime(iso) {
  if (!iso) return "--:--:--";
  try {
    return new Date(iso).toLocaleTimeString("fr-FR", { hour12: false });
  } catch {
    return iso;
  }
}

export function fmtDate(iso) {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString("fr-FR", { hour12: false });
  } catch {
    return iso;
  }
}

export function fmtBytes(n) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(2)} MB`;
}

export async function copyToClipboard(text) {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch (_) { /* fall through */ }
  try {
    const ta = document.createElement("textarea");
    ta.value = text; ta.style.position = "fixed"; ta.style.opacity = "0";
    document.body.appendChild(ta); ta.select();
    document.execCommand("copy");
    document.body.removeChild(ta);
    return true;
  } catch (e) {
    console.debug("copyToClipboard fallback failed:", e);
    return false;
  }
}
