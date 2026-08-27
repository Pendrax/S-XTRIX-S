import React, { useEffect } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { MapContainer, TileLayer, Marker, Popup, useMap } from "react-leaflet";
import L from "leaflet";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ScrollArea } from "@/components/ui/scroll-area";
import { AirplaneTilt, Play, Stop } from "@phosphor-icons/react";
import { toast } from "sonner";

function AutoSize() {
  const map = useMap();
  useEffect(() => {
    const inv = () => map.invalidateSize({ animate: false });
    const a = setTimeout(inv, 150);
    const b = setTimeout(inv, 600);
    window.addEventListener("resize", inv);
    return () => { clearTimeout(a); clearTimeout(b); window.removeEventListener("resize", inv); };
  }, [map]);
  return null;
}

function planeIcon(track) {
  const t = track || 0;
  return L.divIcon({
    className: "adsb-plane-icon",
    html: `<div style="transform:rotate(${t}deg);width:22px;height:22px;display:flex;align-items:center;justify-content:center">
      <svg width="20" height="20" viewBox="0 0 24 24" fill="#06B6D4" stroke="#0A0E12" stroke-width="0.5">
      <path d="M12 2c-.6 0-1 .5-1 1.1V9L2 14.2v1.9l9-2.7V19l-2.2 1.5V22L12 21l3.2 1v-1.5L13 19v-5.6l9 2.7v-1.9L13 9V3.1C13 2.5 12.6 2 12 2z"/></svg>
    </div>`,
    iconSize: [22, 22], iconAnchor: [11, 11],
  });
}

export default function Adsb() {
  const qc = useQueryClient();
  const { data: st } = useQuery({ queryKey: ["adsb-status"], queryFn: api.adsbStatus, refetchInterval: 3000 });
  const { data } = useQuery({ queryKey: ["adsb-data"], queryFn: api.adsbAircraft, refetchInterval: 2000 });
  const running = !!st?.running;
  const installed = !!st?.installed;
  const aircraft = data?.aircraft || [];
  const withPos = aircraft.filter((a) => a.lat != null);
  const center = withPos[0] ? [withPos[0].lat, withPos[0].lon] : [48.8566, 2.3522];

  const toggle = useMutation({
    mutationFn: () => (running ? api.adsbStop() : api.adsbStart({})),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["adsb-status"] }); toast[running ? "info" : "success"](running ? "Réception ADS-B arrêtée" : "dump1090 démarré (1090 MHz)"); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Impossible de démarrer dump1090"),
  });

  return (
    <div className="flex h-full min-h-0" data-testid="adsb-page">
      <div className="flex-1 flex flex-col min-w-0">
        <div className="px-4 py-2.5 border-b border-border flex items-center gap-3 flex-wrap">
          <AirplaneTilt size={16} weight={running ? "fill" : "regular"} className={running ? "text-signal-active" : "text-primary"} />
          <span className="text-sm font-semibold">ADS-B Aviation</span>
          <span className="text-[10px] mono text-muted-foreground">1090 MHz · Mode-S / ADS-B · passif</span>
          {running && (
            <span data-testid="adsb-live" className="text-[10px] mono px-1.5 py-0.5 rounded-sm border border-signal-active/40 text-signal-active flex items-center gap-1">
              <span className="w-1.5 h-1.5 rounded-full bg-signal-active animate-pulse" /> LIVE
            </span>
          )}
          <Input data-testid="adsb-gain" placeholder="gain (auto)" defaultValue="auto" className="h-8 w-24 bg-surface-elevated border-border rounded-sm mono text-xs ml-auto" disabled />
          <Button data-testid="adsb-toggle" size="sm" onClick={() => toggle.mutate()} disabled={!installed && !running} variant={running ? "destructive" : "default"} className="h-8 gap-1.5 rounded-sm">
            {running ? <><Stop size={14} weight="fill" /> Stop</> : <><Play size={14} weight="fill" /> Lancer</>}
          </Button>
        </div>

        <div className="px-4 py-2 border-b border-border grid grid-cols-3 gap-2 text-center" data-testid="adsb-stats">
          <div className="border border-border rounded-sm py-1.5 bg-surface"><div className="mono text-lg font-bold text-signal-active">{data?.count ?? 0}</div><div className="text-[10px] uppercase tracking-wider text-muted-foreground">Avions suivis</div></div>
          <div className="border border-border rounded-sm py-1.5 bg-surface"><div className="mono text-lg font-bold text-primary">{data?.with_position ?? 0}</div><div className="text-[10px] uppercase tracking-wider text-muted-foreground">Avec position</div></div>
          <div className="border border-border rounded-sm py-1.5 bg-surface"><div className="mono text-lg font-bold">{st?.msgs ?? 0}</div><div className="text-[10px] uppercase tracking-wider text-muted-foreground">Messages</div></div>
        </div>

        {!installed && !running && (
          <div className="mx-4 mt-2 text-[11px] text-signal-alert bg-signal-alert/10 border border-signal-alert/30 rounded-sm px-2 py-1.5" data-testid="adsb-unavailable">
            <b>dump1090</b> introuvable — matériel RTL-SDR + dump1090 requis (local Ubuntu). Indisponible dans le cloud.
          </div>
        )}
        {st?.error && <div className="mx-4 mt-2 text-[10px] mono text-signal-alert" data-testid="adsb-error">Erreur : {st.error}</div>}

        <div className="flex-1 min-h-0 relative" data-testid="adsb-map">
          <MapContainer center={center} zoom={8} minZoom={2} maxZoom={14} className="h-full w-full">
            <TileLayer url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" attribution="&copy; OpenStreetMap" className="dark-tiles" maxZoom={19} keepBuffer={4} />
            <AutoSize />
            {withPos.map((a) => (
              <Marker key={a.icao} position={[a.lat, a.lon]} icon={planeIcon(a.track)}>
                <Popup>
                  <div className="mono text-xs">
                    <b className="text-[#06B6D4]">{a.callsign || a.icao}</b><br />
                    ICAO {a.icao}{a.squawk ? ` · squawk ${a.squawk}` : ""}<br />
                    {a.alt_ft != null ? `${a.alt_ft} ft` : "alt ?"} · {a.speed_kt != null ? `${a.speed_kt} kt` : "vit ?"} · cap {a.track != null ? `${Math.round(a.track)}°` : "?"}
                  </div>
                </Popup>
              </Marker>
            ))}
          </MapContainer>
          {withPos.length === 0 && (
            <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
              <div className="text-center text-muted-foreground bg-surface/85 border border-border rounded-sm px-4 py-3" data-testid="adsb-map-empty">
                <AirplaneTilt size={26} className="mx-auto mb-2 opacity-50" />
                <p className="text-xs">Aucun avion positionné pour l'instant</p>
                <p className="text-[10px] mt-0.5">Lancez la réception (RTL-SDR + antenne 1090 MHz) — les aéronefs apparaîtront ici</p>
              </div>
            </div>
          )}
        </div>
      </div>

      <div className="w-96 shrink-0 border-l border-border flex flex-col" data-testid="adsb-list-panel">
        <div className="px-4 h-11 shrink-0 flex items-center gap-2 border-b border-border">
          <span className="text-[10px] uppercase tracking-widest mono text-muted-foreground">Aéronefs</span>
          <span className="ml-auto text-[10px] mono text-muted-foreground">{aircraft.length}</span>
        </div>
        <ScrollArea className="flex-1">
          <div className="divide-y divide-border/40" data-testid="adsb-list">
            {aircraft.length === 0 ? (
              <div className="text-[11px] text-muted-foreground text-center py-12 px-4">Aucun aéronef capté.</div>
            ) : aircraft.map((a) => (
              <div key={a.icao} data-testid="adsb-row" className="px-3 py-1.5 text-[11px] mono hover:bg-white/5 flex items-center gap-2">
                <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${a.lat != null ? "bg-signal-active" : "bg-muted-foreground/40"}`} />
                <span className="text-signal-active w-20 truncate">{a.callsign || a.icao}</span>
                <span className="text-muted-foreground w-14 text-right">{a.alt_ft != null ? `${a.alt_ft}ft` : "—"}</span>
                <span className="text-muted-foreground w-12 text-right">{a.speed_kt != null ? `${Math.round(a.speed_kt)}kt` : "—"}</span>
                <span className="text-muted-foreground w-10 text-right">{a.track != null ? `${Math.round(a.track)}°` : "—"}</span>
              </div>
            ))}
          </div>
        </ScrollArea>
      </div>
    </div>
  );
}
