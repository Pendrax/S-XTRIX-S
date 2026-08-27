import React, { useState, useCallback } from "react";
import { NavLink } from "react-router-dom";
import {
  Waveform, MapTrifold, ClockCounterClockwise, Broadcast, Binary, ShareNetwork,
  WaveTriangle, Fingerprint, WarningOctagon, Path, FilmSlate, Globe, FileAudio,
  LockKeyOpen, Stack, Bell, Radio, Detective, WaveSine, Heartbeat, Brain, SidebarSimple, Compass, Crosshair,
  IdentificationCard, ShieldWarning, Siren, AirplaneTilt, Boat, ChartBar, GpsFix, ShieldCheck, Target,
} from "@phosphor-icons/react";

const GROUPS = [
  {
    label: "Capture & Temps Réel",
    items: [
      { to: "/live", label: "Live Scan", icon: Waveform, testid: "nav-live" },
      { to: "/station", label: "Station 24/7", icon: Heartbeat, testid: "nav-station" },
      { to: "/multirx", label: "Multi-Récepteur", icon: Stack, testid: "nav-multirx" },
      { to: "/capture", label: "Capture Wireshark", icon: ShareNetwork, testid: "nav-capture" },
    ],
  },
  {
    label: "Analyse & Menaces",
    items: [
      { to: "/threats-live", label: "Menaces temps réel", icon: Siren, testid: "nav-threats-live" },
      { to: "/tracker", label: "Suivi tactique", icon: Target, testid: "nav-tracker" },
      { to: "/guardian", label: "BTS Guardian", icon: ShieldCheck, testid: "nav-guardian" },
      { to: "/threats", label: "Détecteur Rogue BTS", icon: WarningOctagon, testid: "nav-threats" },
      { to: "/imsi", label: "IMSI Catcher", icon: Detective, testid: "nav-imsi" },
      { to: "/tmsi", label: "TMSI / Identités", icon: IdentificationCard, testid: "nav-tmsi" },
      { to: "/surveillance", label: "Contre-surveillance", icon: ShieldWarning, testid: "nav-surveillance" },
      { to: "/paging", label: "Détecteur de paging", icon: Bell, testid: "nav-paging" },
      { to: "/correlations", label: "Corrélations", icon: Path, testid: "nav-correlations" },
      { to: "/cipher", label: "Historique chiffrement", icon: LockKeyOpen, testid: "nav-cipher" },
    ],
  },
  {
    label: "Carte & Rejeu",
    items: [
      { to: "/map", label: "Map & Cells", icon: MapTrifold, testid: "nav-map" },
      { to: "/kraken", label: "Radiogoniométrie", icon: Compass, testid: "nav-kraken" },
      { to: "/sigint", label: "SIGINT / RF Map", icon: Crosshair, testid: "nav-sigint" },
      { to: "/spectrum", label: "Spectre / Fréquences", icon: WaveTriangle, testid: "nav-spectrum" },
      { to: "/timeline", label: "Rejeu temporel", icon: FilmSlate, testid: "nav-timeline" },
      { to: "/community", label: "Base communautaire", icon: Globe, testid: "nav-community" },
    ],
  },
  {
    label: "Décodage & RF",
    items: [
      { to: "/rf", label: "Détecteur RF", icon: WaveSine, testid: "nav-rf" },
      { to: "/decode", label: "Décodage GSM", icon: Binary, testid: "nav-decode" },
      { to: "/tetra", label: "Décodeur TETRA", icon: Radio, testid: "nav-tetra" },
      { to: "/gophertrunk", label: "GopherTrunk", icon: Broadcast, testid: "nav-gophertrunk" },
      { to: "/decoder", label: "Décodeur de fichiers", icon: FileAudio, testid: "nav-decoder" },
    ],
  },
  {
    label: "Aéro · Maritime · GNSS",
    items: [
      { to: "/adsb", label: "ADS-B Aviation", icon: AirplaneTilt, testid: "nav-adsb" },
      { to: "/ais", label: "AIS Maritime", icon: Boat, testid: "nav-ais" },
      { to: "/survey", label: "Survey spectre", icon: ChartBar, testid: "nav-survey" },
      { to: "/gnss", label: "Brouillage GNSS", icon: GpsFix, testid: "nav-gnss" },
    ],
  },
  {
    label: "Outils",
    items: [
      { to: "/integrity", label: "Crypto & Intégrité", icon: Fingerprint, testid: "nav-integrity" },
      { to: "/replay", label: "Session Replay", icon: ClockCounterClockwise, testid: "nav-replay" },
      { to: "/ai", label: "Assistant IA", icon: Brain, testid: "nav-ai" },
    ],
  },
];

const STORE_KEY = "xtrix.sidebar.collapsed";

export function Sidebar() {
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(STORE_KEY) === "1");
  const toggle = useCallback(() => {
    setCollapsed((c) => {
      const n = !c;
      localStorage.setItem(STORE_KEY, n ? "1" : "0");
      return n;
    });
  }, []);

  return (
    <aside
      data-testid="app-sidebar"
      className={`${collapsed ? "w-16" : "w-64"} shrink-0 h-full border-r border-border bg-surface flex flex-col z-20 transition-[width] duration-300 ease-out`}
    >
      {/* Brand + collapse */}
      <div className="h-14 shrink-0 flex items-center gap-2.5 px-3 border-b border-border">
        <div className="w-9 h-9 shrink-0 flex items-center justify-center border border-border rounded-sm bg-surface-elevated">
          <Broadcast size={20} weight="duotone" className="text-primary" />
        </div>
        {!collapsed && (
          <div className="flex flex-col leading-none min-w-0">
            <span className="mono text-[13px] font-bold tracking-wider text-foreground truncate">S XTRIX</span>
            <span className="mono text-[9px] tracking-widest text-muted-foreground uppercase">Passif · SIGINT</span>
          </div>
        )}
        <button
          data-testid="sidebar-toggle"
          onClick={toggle}
          title={collapsed ? "Déplier" : "Replier"}
          className="ml-auto w-7 h-7 flex items-center justify-center rounded-sm text-muted-foreground hover:bg-white/5 hover:text-foreground transition-colors"
        >
          <SidebarSimple size={16} />
        </button>
      </div>

      {/* Nav groups */}
      <nav className="flex-1 overflow-y-auto overflow-x-hidden py-4 space-y-5 custom-scrollbar">
        {GROUPS.map((g) => (
          <div key={g.label} className="flex flex-col space-y-0.5">
            <div className={`px-4 mb-1 h-4 flex items-center transition-opacity duration-200 ${collapsed ? "opacity-0" : "opacity-100"}`}>
              {!collapsed && (
                <span className="mono text-[9px] tracking-widest text-muted-foreground uppercase truncate">{g.label}</span>
              )}
            </div>
            {g.items.map((n) => {
              const Icon = n.icon;
              return (
                <NavLink
                  key={n.to}
                  to={n.to}
                  data-testid={n.testid}
                  title={collapsed ? n.label : undefined}
                  className={({ isActive }) =>
                    `group relative flex items-center h-9 mx-2 rounded-sm transition-colors duration-150 ${collapsed ? "justify-center px-0" : "px-3"} ${
                      isActive
                        ? "bg-white/10 text-foreground font-medium before:absolute before:left-0 before:top-1 before:bottom-1 before:w-[2px] before:bg-primary before:rounded-r-sm"
                        : "text-muted-foreground hover:bg-white/5 hover:text-foreground"
                    }`
                  }
                >
                  <Icon size={18} weight="regular" className="shrink-0" />
                  {!collapsed && <span className="ml-3 text-[13px] truncate">{n.label}</span>}
                  {collapsed && (
                    <span className="pointer-events-none absolute left-[52px] whitespace-nowrap bg-surface-elevated border border-border px-2 py-1 text-xs rounded-sm opacity-0 group-hover:opacity-100 transition-opacity z-50">
                      {n.label}
                    </span>
                  )}
                </NavLink>
              );
            })}
          </div>
        ))}
      </nav>
    </aside>
  );
}
