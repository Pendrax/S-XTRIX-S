import {
  AirplaneTilt, Boat, IdentificationCard, WaveSine, ShieldWarning,
} from "@phosphor-icons/react";

export const KIND = {
  aircraft: { label: "Aéronef", icon: AirplaneTilt, color: "#22D3EE" },
  ship: { label: "Navire", icon: Boat, color: "#38BDF8" },
  cellular: { label: "Cellulaire", icon: IdentificationCard, color: "#A78BFA" },
  bts: { label: "Rogue BTS", icon: ShieldWarning, color: "#F97316" },
  rf: { label: "Émetteur RF", icon: WaveSine, color: "#34D399" },
};
export const SOURCE = {
  adsb: "ADS-B", ais: "AIS", sigint: "SIGINT", rogue_bts: "Rogue BTS",
  tmsi: "TMSI", kraken: "KrakenSDR", manual: "Manuel",
};
export const SEV_COLOR = { critical: "#EF4444", high: "#F97316", warning: "#F59E0B", info: "#22D3EE" };
export const SEV_LABEL = { critical: "CRITIQUE", high: "ÉLEVÉ", warning: "MODÉRÉ", info: "INFO" };

export const fmtT = (ts) => (ts ? new Date(ts * 1000).toLocaleTimeString() : "—");
export const trackColor = (t, mode) =>
  mode === "kind" ? (KIND[t.kind]?.color || "#94A3B8") : (SEV_COLOR[t.severity] || "#22D3EE");
