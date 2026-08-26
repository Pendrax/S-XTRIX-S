import React from "react";
import { NavLink } from "react-router-dom";
import { Waveform, MapTrifold, ClockCounterClockwise, Broadcast, Binary, ShareNetwork, WaveTriangle, Fingerprint, WarningOctagon, Path, FilmSlate, Globe, FileAudio, LockKeyOpen, Stack, Bell, Radio, Detective, WaveSine, Heartbeat } from "@phosphor-icons/react";

const NAV = [
  { to: "/live", label: "Live Scan", icon: Waveform, testid: "nav-live" },
  { to: "/spectrum", label: "Spectre / Fréquences", icon: WaveTriangle, testid: "nav-spectrum" },
  { to: "/map", label: "Map & Cells", icon: MapTrifold, testid: "nav-map" },
  { to: "/threats", label: "Détecteur Rogue BTS", icon: WarningOctagon, testid: "nav-threats" },
  { to: "/paging", label: "Détecteur de paging", icon: Bell, testid: "nav-paging" },
  { to: "/multirx", label: "Multi-Récepteur", icon: Stack, testid: "nav-multirx" },
  { to: "/tetra", label: "Décodeur TETRA", icon: Radio, testid: "nav-tetra" },
  { to: "/imsi", label: "IMSI Catcher", icon: Detective, testid: "nav-imsi" },
  { to: "/rf", label: "Détecteur RF (toute fréquence)", icon: WaveSine, testid: "nav-rf" },
  { to: "/station", label: "Station 24/7", icon: Heartbeat, testid: "nav-station" },
  { to: "/correlations", label: "Corrélations / Menaces persistantes", icon: Path, testid: "nav-correlations" },
  { to: "/timeline", label: "Rejeu temporel", icon: FilmSlate, testid: "nav-timeline" },
  { to: "/community", label: "Base communautaire", icon: Globe, testid: "nav-community" },
  { to: "/cipher", label: "Historique du chiffrement", icon: LockKeyOpen, testid: "nav-cipher" },
  { to: "/decode", label: "Décodage GSM", icon: Binary, testid: "nav-decode" },
  { to: "/decoder", label: "Décodeur de fichiers (grgsm_decode)", icon: FileAudio, testid: "nav-decoder" },
  { to: "/capture", label: "Capture Wireshark", icon: ShareNetwork, testid: "nav-capture" },
  { to: "/integrity", label: "Crypto & Intégrité", icon: Fingerprint, testid: "nav-integrity" },
  { to: "/replay", label: "Session Replay", icon: ClockCounterClockwise, testid: "nav-replay" },
];

export function Sidebar() {
  return (
    <aside className="w-16 shrink-0 border-r border-border bg-surface flex flex-col items-center py-4 gap-2 z-20 overflow-y-auto">
      <div className="mb-4 w-10 h-10 flex items-center justify-center border border-border rounded-sm bg-surface-elevated">
        <Broadcast size={22} weight="duotone" className="text-primary" />
      </div>
      {NAV.map((n) => {
        const Icon = n.icon;
        return (
          <NavLink
            key={n.to}
            to={n.to}
            data-testid={n.testid}
            title={n.label}
            className={({ isActive }) =>
              `group relative w-11 h-11 flex items-center justify-center rounded-sm transition-colors duration-100 ${
                isActive
                  ? "bg-surface-elevated text-primary border-l-2 border-primary"
                  : "text-muted-foreground hover:bg-white/5 hover:text-foreground"
              }`
            }
          >
            <Icon size={22} weight="regular" />
            <span className="pointer-events-none absolute left-14 whitespace-nowrap bg-surface-elevated border border-border px-2 py-1 text-xs rounded-sm opacity-0 group-hover:opacity-100 transition-opacity z-50">
              {n.label}
            </span>
          </NavLink>
        );
      })}
    </aside>
  );
}
