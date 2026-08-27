import React, { useEffect } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { MapContainer, TileLayer, Marker, Popup, useMap } from "react-leaflet";
import L from "leaflet";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Boat, Play, Stop } from "@phosphor-icons/react";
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

function shipIcon(cog) {
  const t = cog || 0;
  return L.divIcon({
    className: "ais-ship-icon",
    html: `<div style="transform:rotate(${t}deg);width:18px;height:18px;display:flex;align-items:center;justify-content:center">
      <svg width="16" height="16" viewBox="0 0 24 24" fill="#10B981" stroke="#0A0E12" stroke-width="0.6">
      <path d="M12 2 L18 20 L12 16 L6 20 Z"/></svg>
    </div>`,
    iconSize: [18, 18], iconAnchor: [9, 9],
  });
}

export default function Ais() {
  const qc = useQueryClient();
  const { data: st } = useQuery({ queryKey: ["ais-status"], queryFn: api.aisStatus, refetchInterval: 3000 });
  const { data } = useQuery({ queryKey: ["ais-data"], queryFn: api.aisShips, refetchInterval: 2500 });
  const running = !!st?.running;
  const installed = !!st?.installed;
  const ships = data?.ships || [];
  const withPos = ships.filter((s) => s.lat != null);
  const center = withPos[0] ? [withPos[0].lat, withPos[0].lon] : [48.8566, 2.3522];

  const toggle = useMutation({
    mutationFn: () => (running ? api.aisStop() : api.aisStart({})),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["ais-status"] }); toast[running ? "info" : "success"](running ? "Réception AIS arrêtée" : "rtl_ais démarré (162 MHz)"); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Impossible de démarrer rtl_ais"),
  });

  return (
    <div className="flex h-full min-h-0" data-testid="ais-page">
      <div className="flex-1 flex flex-col min-w-0">
        <div className="px-4 py-2.5 border-b border-border flex items-center gap-3 flex-wrap">
          <Boat size={16} weight={running ? "fill" : "regular"} className={running ? "text-signal-trusted" : "text-primary"} />
          <span className="text-sm font-semibold">AIS Maritime</span>
          <span className="text-[10px] mono text-muted-foreground">161.975 / 162.025 MHz · AIVDM · passif</span>
          {running && (
            <span data-testid="ais-live" className="text-[10px] mono px-1.5 py-0.5 rounded-sm border border-signal-active/40 text-signal-active flex items-center gap-1">
              <span className="w-1.5 h-1.5 rounded-full bg-signal-active animate-pulse" /> LIVE
            </span>
          )}
          <Button data-testid="ais-toggle" size="sm" onClick={() => toggle.mutate()} disabled={!installed && !running} variant={running ? "destructive" : "default"} className="h-8 gap-1.5 rounded-sm ml-auto">
            {running ? <><Stop size={14} weight="fill" /> Stop</> : <><Play size={14} weight="fill" /> Lancer</>}
          </Button>
        </div>

        <div className="px-4 py-2 border-b border-border grid grid-cols-3 gap-2 text-center" data-testid="ais-stats">
          <div className="border border-border rounded-sm py-1.5 bg-surface"><div className="mono text-lg font-bold text-signal-trusted">{data?.count ?? 0}</div><div className="text-[10px] uppercase tracking-wider text-muted-foreground">Navires suivis</div></div>
          <div className="border border-border rounded-sm py-1.5 bg-surface"><div className="mono text-lg font-bold text-primary">{data?.with_position ?? 0}</div><div className="text-[10px] uppercase tracking-wider text-muted-foreground">Avec position</div></div>
          <div className="border border-border rounded-sm py-1.5 bg-surface"><div className="mono text-lg font-bold">{st?.msgs ?? 0}</div><div className="text-[10px] uppercase tracking-wider text-muted-foreground">Messages</div></div>
        </div>

        {!installed && !running && (
          <div className="mx-4 mt-2 text-[11px] text-signal-alert bg-signal-alert/10 border border-signal-alert/30 rounded-sm px-2 py-1.5" data-testid="ais-unavailable">
            <b>rtl_ais</b> introuvable — matériel RTL-SDR + rtl-ais requis (local Ubuntu). Indisponible dans le cloud.
          </div>
        )}
        {st?.error && <div className="mx-4 mt-2 text-[10px] mono text-signal-alert" data-testid="ais-error">Erreur : {st.error}</div>}

        <div className="flex-1 min-h-0 relative" data-testid="ais-map">
          <MapContainer center={center} zoom={9} minZoom={2} maxZoom={16} className="h-full w-full">
            <TileLayer url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" attribution="&copy; OpenStreetMap" className="dark-tiles" maxZoom={19} keepBuffer={4} />
            <AutoSize />
            {withPos.map((s) => (
              <Marker key={s.mmsi} position={[s.lat, s.lon]} icon={shipIcon(s.cog)}>
                <Popup>
                  <div className="mono text-xs">
                    <b className="text-[#10B981]">{s.name || `MMSI ${s.mmsi}`}</b><br />
                    MMSI {s.mmsi}{s.ship_type ? ` · ${s.ship_type}` : ""}<br />
                    {s.sog != null ? `${s.sog} kn` : "vit ?"} · cap {s.cog != null ? `${Math.round(s.cog)}°` : "?"}
                  </div>
                </Popup>
              </Marker>
            ))}
          </MapContainer>
          {withPos.length === 0 && (
            <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
              <div className="text-center text-muted-foreground bg-surface/85 border border-border rounded-sm px-4 py-3" data-testid="ais-map-empty">
                <Boat size={26} className="mx-auto mb-2 opacity-50" />
                <p className="text-xs">Aucun navire positionné pour l'instant</p>
                <p className="text-[10px] mt-0.5">Lancez la réception (RTL-SDR + antenne VHF marine) — les navires apparaîtront ici</p>
              </div>
            </div>
          )}
        </div>
      </div>

      <div className="w-96 shrink-0 border-l border-border flex flex-col" data-testid="ais-list-panel">
        <div className="px-4 h-11 shrink-0 flex items-center gap-2 border-b border-border">
          <span className="text-[10px] uppercase tracking-widest mono text-muted-foreground">Navires</span>
          <span className="ml-auto text-[10px] mono text-muted-foreground">{ships.length}</span>
        </div>
        <ScrollArea className="flex-1">
          <div className="divide-y divide-border/40" data-testid="ais-list">
            {ships.length === 0 ? (
              <div className="text-[11px] text-muted-foreground text-center py-12 px-4">Aucun navire capté.</div>
            ) : ships.map((s) => (
              <div key={s.mmsi} data-testid="ais-row" className="px-3 py-1.5 text-[11px] mono hover:bg-white/5 flex items-center gap-2">
                <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${s.lat != null ? "bg-signal-trusted" : "bg-muted-foreground/40"}`} />
                <span className="text-signal-trusted flex-1 truncate">{s.name || s.mmsi}</span>
                <span className="text-muted-foreground w-14 text-right">{s.sog != null ? `${s.sog}kn` : "—"}</span>
                <span className="text-muted-foreground w-10 text-right">{s.cog != null ? `${Math.round(s.cog)}°` : "—"}</span>
              </div>
            ))}
          </div>
        </ScrollArea>
      </div>
    </div>
  );
}
