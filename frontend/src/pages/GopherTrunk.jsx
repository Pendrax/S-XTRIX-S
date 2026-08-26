import React, { useState, useEffect, useRef, useMemo } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { MapContainer, TileLayer, CircleMarker, Polyline, Popup, useMap } from "react-leaflet";
import { api } from "@/lib/api";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { EmptyState } from "@/components/EmptyState";
import { Broadcast, Play, Stop, Gear, SpeakerHigh, UsersThree, Stack, MapPin, Trash, ClockCounterClockwise, Pause } from "@phosphor-icons/react";
import { toast } from "sonner";

function Stat({ label, value, tone }) {
  return (
    <div className="border border-border rounded-sm px-3 py-2 bg-surface min-w-[92px]">
      <div className="text-[9px] uppercase tracking-wider text-muted-foreground">{label}</div>
      <div className={`mono text-lg font-bold ${tone || "text-foreground"}`}>{value}</div>
    </div>
  );
}

const callTg = (c) => String(c.talkgroup ?? c.tg ?? c.talkgroup_id ?? c.talkgroup_alias ?? "");

const callTs = (c) => {
  const raw = c.start_time ?? c.timestamp ?? c.ts ?? c.time ?? c.start ?? null;
  if (raw == null) return null;
  if (typeof raw === "number") return raw > 1e12 ? raw : raw * 1000;
  const t = Date.parse(raw);
  return isNaN(t) ? null : t;
};

function AutoSize() {
  const map = useMap();
  useEffect(() => { const t = setTimeout(() => map.invalidateSize({ animate: false }), 200); return () => clearTimeout(t); }, [map]);
  return null;
}

function GTMap({ markers, pings, trail, now }) {
  const center = markers[0] ? [markers[0].lat, markers[0].lon] : [48.8566, 2.3522];
  return (
    <MapContainer center={center} zoom={12} minZoom={3} maxZoom={19} className="h-full w-full">
      <TileLayer url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" attribution="&copy; OpenStreetMap" className="dark-tiles" maxZoom={19} keepBuffer={4} />
      <AutoSize />
      {trail.length >= 2 && (
        <Polyline positions={trail.map((t) => [t.lat, t.lon])} pathOptions={{ color: "#EF4444", weight: 2, opacity: 0.45, dashArray: "4 6" }} />
      )}
      {markers.map((m) => (
        <CircleMarker key={m.key} center={[m.lat, m.lon]} radius={m.active ? 12 : 7}
          pathOptions={{ color: m.active ? "#EF4444" : "#06B6D4", fillColor: m.active ? "#EF4444" : "#06B6D4", fillOpacity: m.active ? 0.6 : 0.4, weight: m.active ? 3 : 1.5 }}>
          <Popup><div className="mono text-xs">
            <b style={{ color: m.active ? "#EF4444" : "#06B6D4" }}>{m.label}</b><br />
            TG {m.key}<br />{m.count} appel(s){m.active ? " · EN COURS" : ""}
          </div></Popup>
        </CircleMarker>
      ))}
      {pings.map((p) => {
        const age = (now - p.ts) / 1000;
        const k = Math.min(age / 6, 1);
        return (
          <CircleMarker key={p.id} center={[p.lat, p.lon]} radius={8 + 34 * k} interactive={false}
            pathOptions={{ color: "#EF4444", fill: false, weight: 2, opacity: 0.85 * (1 - k) }} />
        );
      })}
    </MapContainer>
  );
}

export default function GopherTrunk() {
  const qc = useQueryClient();
  const [showCfg, setShowCfg] = useState(false);
  const [baseUrl, setBaseUrl] = useState("");
  const [configPath, setConfigPath] = useState("");
  const [hydrated, setHydrated] = useState(false);
  const [locTg, setLocTg] = useState("");
  const [locLat, setLocLat] = useState("");
  const [locLon, setLocLon] = useState("");
  const [locLabel, setLocLabel] = useState("");

  const { data: st } = useQuery({ queryKey: ["gt-status"], queryFn: api.gophertrunkStatus, refetchInterval: 3000 });
  const reachable = !!st?.reachable;
  const { data: cd } = useQuery({ queryKey: ["gt-calls"], queryFn: () => api.gophertrunkCalls(100), refetchInterval: 4000, enabled: reachable });
  const { data: sysd } = useQuery({ queryKey: ["gt-systems"], queryFn: api.gophertrunkSystems, refetchInterval: 10000, enabled: reachable });
  const { data: tgd } = useQuery({ queryKey: ["gt-tg"], queryFn: api.gophertrunkTalkgroups, refetchInterval: 10000, enabled: reachable });
  const { data: locd } = useQuery({ queryKey: ["gt-locs"], queryFn: api.gophertrunkTgLocations, refetchInterval: 8000 });

  useEffect(() => {
    if (st && !hydrated) { setBaseUrl(st.base_url || "http://localhost:8080"); setConfigPath(st.config_path || ""); setHydrated(true); }
  }, [st, hydrated]);

  const saveM = useMutation({ mutationFn: () => api.gophertrunkConfig({ base_url: baseUrl, config_path: configPath }), onSuccess: () => { toast.success("Configuration enregistrée"); qc.invalidateQueries({ queryKey: ["gt-status"] }); setShowCfg(false); }, onError: (e) => toast.error(e?.response?.data?.detail || "Erreur") });
  const startM = useMutation({ mutationFn: api.gophertrunkStart, onSuccess: () => { toast.success("GopherTrunk démarré"); qc.invalidateQueries({ queryKey: ["gt-status"] }); }, onError: (e) => toast.error(e?.response?.data?.detail || "Démarrage impossible") });
  const stopM = useMutation({ mutationFn: api.gophertrunkStop, onSuccess: () => { toast.info("GopherTrunk arrêté"); qc.invalidateQueries({ queryKey: ["gt-status"] }); } });
  const saveLocM = useMutation({
    mutationFn: () => api.gophertrunkSetTgLocation({ tg: locTg, lat: Number(locLat), lon: Number(locLon), label: locLabel }),
    onSuccess: () => { toast.success(`Talkgroup ${locTg} géolocalisé`); setLocTg(""); setLocLat(""); setLocLon(""); setLocLabel(""); qc.invalidateQueries({ queryKey: ["gt-locs"] }); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Erreur"),
  });
  const delLocM = useMutation({ mutationFn: (tg) => api.gophertrunkDelTgLocation(tg), onSuccess: () => qc.invalidateQueries({ queryKey: ["gt-locs"] }) });

  const calls = cd?.calls || [];
  const systems = sysd?.systems || [];
  const talkgroups = tgd?.talkgroups || [];
  const locations = locd?.locations || {};
  const running = !!st?.running;
  const binaryPresent = !!st?.binary_present;
  const activeCalls = calls.filter((c) => c.active || c.state === "active" || (!c.end_time && !c.ended_at && c.start_time));

  const markers = Object.entries(locations).map(([k, loc]) => ({
    key: k, lat: loc.lat, lon: loc.lon, label: loc.label || k,
    count: calls.filter((c) => callTg(c) === k).length,
    active: activeCalls.some((c) => callTg(c) === k),
  }));

  // ---- call animation (live + time replay) ----
  const seenRef = useRef(new Set());
  const firstRef = useRef(true);
  const replaySeen = useRef(new Set());
  const clockRef = useRef(0);
  const [pings, setPings] = useState([]);
  const [trail, setTrail] = useState([]);
  const [now, setNow] = useState(Date.now());
  const [replay, setReplay] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(300);
  const [windowH, setWindowH] = useState(6);
  const [clock, setClock] = useState(0);

  const locatedCalls = useMemo(() => calls
    .map((c) => ({ id: String(c.id ?? `${callTg(c)}-${callTs(c)}`), tg: callTg(c), ts: callTs(c) }))
    .filter((x) => x.ts && locations[x.tg])
    .sort((a, b) => a.ts - b.ts), [calls, locations]);

  const replayWindow = () => {
    const end = Date.now();
    if (windowH === 0) return [locatedCalls[0]?.ts || end - 3600e3, end];
    return [end - windowH * 3600e3, end];
  };
  const startReplay = () => {
    const [s] = replayWindow();
    clockRef.current = s; setClock(s);
    replaySeen.current = new Set(); setPings([]); setTrail([]);
    setReplay(true); setPlaying(true);
  };
  const stopReplay = () => { setReplay(false); setPlaying(false); setPings([]); setTrail([]); };

  useEffect(() => {   // age pings/trail in real time
    const t = setInterval(() => {
      const n = Date.now(); setNow(n);
      setPings((p) => p.filter((x) => n - x.ts < 6500));
      setTrail((tr) => tr.filter((x) => n - x.ts < 40000));
    }, 500);
    return () => clearInterval(t);
  }, []);

  useEffect(() => {   // live: pulse each newly-arrived call
    if (replay) return;
    const additions = [];
    calls.forEach((c) => {
      const id = String(c.id ?? `${callTg(c)}-${c.start_time ?? c.freq_mhz ?? ""}`);
      if (seenRef.current.has(id)) return;
      seenRef.current.add(id);
      const loc = locations[callTg(c)];
      if (loc) additions.push({ id, key: callTg(c), lat: loc.lat, lon: loc.lon, ts: Date.now() });
    });
    if (firstRef.current) { firstRef.current = false; return; }
    if (additions.length) {
      setPings((p) => [...p, ...additions].slice(-40));
      setTrail((tr) => [...tr, ...additions.map((f) => ({ lat: f.lat, lon: f.lon, ts: f.ts }))].slice(-14));
    }
  }, [calls, locations, replay]);

  useEffect(() => {   // reset replay clock when the window changes
    if (!replay) return;
    const [s] = replayWindow();
    clockRef.current = s; setClock(s);
    replaySeen.current = new Set(); setPings([]); setTrail([]);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [windowH]);

  useEffect(() => {   // replay driver: advance a virtual clock across the window
    if (!replay || !playing) return;
    const end = replayWindow()[1];
    const iv = setInterval(() => {
      const prev = clockRef.current;
      const next = Math.min(prev + speed * 200, end);
      clockRef.current = next; setClock(next);
      const adds = locatedCalls.filter((x) => x.ts > prev && x.ts <= next && !replaySeen.current.has(x.id));
      if (adds.length) {
        const n2 = Date.now();
        const ps = adds.map((x) => { replaySeen.current.add(x.id); const loc = locations[x.tg]; return { id: `${x.id}-${n2}`, key: x.tg, lat: loc.lat, lon: loc.lon, ts: n2 }; });
        setPings((p) => [...p, ...ps].slice(-40));
        setTrail((tr) => [...tr, ...ps.map((f) => ({ lat: f.lat, lon: f.lon, ts: f.ts }))].slice(-14));
      }
      if (next >= end) setPlaying(false);
    }, 200);
    return () => clearInterval(iv);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [replay, playing, speed, windowH, locatedCalls, locations]);

  const LocationManager = (
    <div className="border-t border-border pt-2 space-y-2" data-testid="gt-loc-manager">
      <div className="text-[10px] uppercase tracking-wider text-muted-foreground flex items-center gap-1.5"><MapPin size={12} /> Géolocalisation des talkgroups (carte live)</div>
      <div className="flex items-end gap-2 flex-wrap">
        <div className="w-28"><label className="text-[9px] text-muted-foreground">Talkgroup</label><Input data-testid="gt-loc-tg" value={locTg} onChange={(e) => setLocTg(e.target.value)} placeholder="TG 101" className="h-8 rounded-sm text-xs mono mt-0.5" /></div>
        <div className="w-24"><label className="text-[9px] text-muted-foreground">Lat</label><Input data-testid="gt-loc-lat" value={locLat} onChange={(e) => setLocLat(e.target.value)} placeholder="48.85" className="h-8 rounded-sm text-xs mono mt-0.5" /></div>
        <div className="w-24"><label className="text-[9px] text-muted-foreground">Lon</label><Input data-testid="gt-loc-lon" value={locLon} onChange={(e) => setLocLon(e.target.value)} placeholder="2.35" className="h-8 rounded-sm text-xs mono mt-0.5" /></div>
        <div className="w-28"><label className="text-[9px] text-muted-foreground">Libellé</label><Input data-testid="gt-loc-label" value={locLabel} onChange={(e) => setLocLabel(e.target.value)} placeholder="Police" className="h-8 rounded-sm text-xs mt-0.5" /></div>
        <Button data-testid="gt-loc-save" size="sm" onClick={() => saveLocM.mutate()} disabled={!locTg || !locLat || !locLon || saveLocM.isPending} className="h-8 rounded-sm">Assigner</Button>
      </div>
      {Object.keys(locations).length > 0 ? (
        <div className="flex flex-wrap gap-1.5" data-testid="gt-loc-list">
          {Object.entries(locations).map(([k, loc]) => (
            <span key={k} className="mono text-[10px] px-1.5 py-0.5 rounded-sm border border-border bg-surface text-foreground flex items-center gap-1">
              {loc.label || k} <button data-testid={`gt-loc-del-${k}`} onClick={() => delLocM.mutate(k)} className="text-signal-alert hover:opacity-70"><Trash size={11} /></button>
            </span>
          ))}
        </div>
      ) : (
        <div className="text-[10px] text-muted-foreground" data-testid="gt-loc-list">Aucun talkgroup géolocalisé — assignez lat/lon pour les épingler sur la carte live.</div>
      )}
    </div>
  );

  return (
    <div className="flex flex-col h-full min-h-0" data-testid="gophertrunk-page">
      <div className="px-4 py-2.5 border-b border-border flex items-center gap-3 flex-wrap">
        <Broadcast size={16} className="text-primary" weight="duotone" />
        <span className="text-sm font-semibold">GopherTrunk — Radio numérique trunked</span>
        <span data-testid="gt-status" className={`text-[10px] mono px-1.5 py-0.5 rounded-sm border ${reachable ? "border-signal-active/40 text-signal-active" : "border-border text-muted-foreground"}`}>
          {reachable ? (running ? "EN LIGNE · DÉMON LOCAL" : "EN LIGNE") : "hors ligne"}
        </span>
        {st?.health?.version && <span className="text-[10px] mono text-muted-foreground">v{st.health.version}</span>}
        <div className="ml-auto flex items-center gap-2">
          {running ? (
            <Button data-testid="gt-stop-btn" size="sm" variant="outline" onClick={() => stopM.mutate()} className="h-7 gap-1.5 rounded-sm text-[11px] border-signal-alert/50 text-signal-alert"><Stop size={13} /> Arrêter</Button>
          ) : (
            <Button data-testid="gt-start-btn" size="sm" onClick={() => startM.mutate()} disabled={startM.isPending || !binaryPresent} className="h-7 gap-1.5 rounded-sm text-[11px]"><Play size={13} weight="fill" /> Démarrer le démon</Button>
          )}
          <button data-testid="gt-config-btn" onClick={() => setShowCfg((v) => !v)} className={`w-7 h-7 flex items-center justify-center rounded-sm border border-border hover:bg-white/5 transition-colors ${showCfg ? "text-primary" : "text-muted-foreground"}`}><Gear size={15} /></button>
        </div>
      </div>

      {showCfg && (
        <div className="px-4 py-3 border-b border-border bg-surface space-y-3" data-testid="gt-config">
          <div className="flex items-end gap-3 flex-wrap">
            <div className="w-64"><label className="text-[9px] uppercase tracking-wider text-muted-foreground">URL du démon GopherTrunk</label>
              <Input data-testid="gt-base-url" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} placeholder="http://localhost:8080" className="h-9 rounded-sm text-xs mono mt-0.5" /></div>
            <div className="w-72"><label className="text-[9px] uppercase tracking-wider text-muted-foreground">Fichier config.yaml (démarrage local)</label>
              <Input data-testid="gt-config-path" value={configPath} onChange={(e) => setConfigPath(e.target.value)} placeholder="/opt/gophertrunk/config.yaml" className="h-9 rounded-sm text-xs mono mt-0.5" /></div>
            <Button data-testid="gt-save" size="sm" onClick={() => saveM.mutate()} disabled={saveM.isPending} className="h-9 rounded-sm">Enregistrer</Button>
          </div>
          <p className="text-[10px] text-muted-foreground">Scanner radio numérique trunked (P25/DMR/TETRA/NXDN/Motorola/EDACS/LTR…) — binaire Go pur. Installez-le en local via <span className="mono">./install-gophertrunk.sh</span>, configurez vos systèmes dans <span className="mono">config.yaml</span>. Indisponible en cloud.</p>
          {st?.stderr_tail?.length > 0 && <pre className="text-[10px] mono text-signal-alert bg-background border border-border rounded-sm p-2 max-h-28 overflow-auto" data-testid="gt-stderr">{st.stderr_tail.join("\n")}</pre>}
          {LocationManager}
        </div>
      )}

      {!reachable ? (
        <div className="flex-1 min-h-0">
          <EmptyState testid="gt-unavailable" icon={Broadcast} code="DÉMON HORS LIGNE"
            title="GopherTrunk indisponible"
            description={binaryPresent
              ? "Binaire présent — cliquez « Démarrer le démon » (nécessite une clé SDR et un config.yaml valide)."
              : "Scanner trunked P25/DMR/TETRA/NXDN local (binaire Go pur). Installez-le via ./install-gophertrunk.sh puis configurez vos systèmes. La géolocalisation des talkgroups (⚙) reste configurable hors ligne."}
            action={<span className="mono text-[11px] text-muted-foreground">{st?.base_url}</span>} />
        </div>
      ) : (
        <div className="flex-1 flex min-h-0">
          <div className="flex-1 min-w-0 border-r border-border flex flex-col">
            {markers.length > 0 && (
              <div className="shrink-0 border-b border-border">
                <div className="px-3 py-1.5 flex items-center gap-2 flex-wrap bg-surface border-b border-border/50" data-testid="gt-replay-bar">
                  <button data-testid="gt-replay-toggle" onClick={() => (replay ? stopReplay() : startReplay())}
                    className={`text-[11px] mono px-2 py-1 rounded-sm border flex items-center gap-1.5 transition-colors ${replay ? "border-primary bg-primary/15 text-primary" : "border-border text-muted-foreground hover:bg-white/5"}`}>
                    <ClockCounterClockwise size={13} /> Rejeu {replay ? "ON" : "OFF"}
                  </button>
                  {replay ? (
                    <>
                      <button data-testid="gt-replay-play" onClick={() => setPlaying((v) => !v)} className="text-[11px] px-2 py-1 rounded-sm border border-border text-foreground flex items-center gap-1">
                        {playing ? <><Pause size={12} weight="fill" /> Pause</> : <><Play size={12} weight="fill" /> Lecture</>}
                      </button>
                      <select data-testid="gt-replay-window" value={windowH} onChange={(e) => setWindowH(Number(e.target.value))} className="text-[11px] mono bg-surface border border-border rounded-sm px-1.5 py-1">
                        <option value={1}>1 h</option><option value={6}>6 h</option><option value={24}>24 h</option><option value={0}>tout</option>
                      </select>
                      <select data-testid="gt-replay-speed" value={speed} onChange={(e) => setSpeed(Number(e.target.value))} className="text-[11px] mono bg-surface border border-border rounded-sm px-1.5 py-1">
                        <option value={60}>60×</option><option value={300}>300×</option><option value={900}>900×</option>
                      </select>
                      <span className="text-[10px] mono text-muted-foreground ml-auto" data-testid="gt-replay-clock">{clock ? new Date(clock).toLocaleTimeString() : "—"} · {locatedCalls.length} appels géoloc.</span>
                    </>
                  ) : (
                    <span className="text-[10px] mono text-muted-foreground ml-auto">Live · {markers.length} talkgroup(s) · {activeCalls.length} actif(s)</span>
                  )}
                </div>
                <div className="h-60 relative" data-testid="gt-map">
                  <GTMap markers={markers} pings={pings} trail={trail} now={now} />
                </div>
              </div>
            )}
            <ScrollArea className="flex-1">
              <div className="p-4 space-y-4">
                <div className="flex gap-2 flex-wrap" data-testid="gt-stats">
                  <Stat label="Systèmes" value={systems.length} />
                  <Stat label="Appels" value={calls.length} />
                  <Stat label="Actifs" value={activeCalls.length} tone={activeCalls.length ? "text-signal-active" : "text-foreground"} />
                  <Stat label="Talkgroups" value={talkgroups.length} />
                  <Stat label="Géolocalisés" value={Object.keys(locations).length} />
                </div>

                {systems.length > 0 && (
                  <div data-testid="gt-systems">
                    <div className="text-[10px] uppercase tracking-wider text-muted-foreground mb-1.5 flex items-center gap-1"><Stack size={12} /> Systèmes trunked</div>
                    <div className="space-y-1">
                      {systems.map((s, i) => (
                        <div key={s.name || s.id || `sys-${i}`} className="border border-border rounded-sm px-2 py-1.5 bg-surface flex items-center gap-2 text-[11px] mono">
                          <span className="text-foreground font-semibold">{s.name || s.id || `Système ${i + 1}`}</span>
                          {s.protocol && <span className="text-primary">{s.protocol}</span>}
                          {(s.control_channel || s.cc) && <span className="text-muted-foreground">CC {s.control_channel || s.cc}</span>}
                          {(s.locked || s.cc_locked) && <span className="text-signal-active ml-auto">verrouillé</span>}
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {talkgroups.length > 0 && (
                  <div data-testid="gt-talkgroups">
                    <div className="text-[10px] uppercase tracking-wider text-muted-foreground mb-1.5 flex items-center gap-1"><UsersThree size={12} /> Talkgroups</div>
                    <div className="flex flex-wrap gap-1.5">
                      {talkgroups.slice(0, 60).map((tg, i) => (
                        <span key={`${tg.id ?? tg.alias ?? tg.name ?? tg}-${i}`} className="mono text-[10px] px-1.5 py-0.5 rounded-sm border border-border bg-surface text-foreground">{tg.alias || tg.name || tg.id || String(tg)}</span>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </ScrollArea>
          </div>

          {/* Calls with audio */}
          <div className="w-96 shrink-0 flex flex-col">
            <div className="px-3 py-2 border-b border-border text-[10px] uppercase tracking-wider text-muted-foreground flex items-center gap-1.5"><SpeakerHigh size={13} /> Journal des appels ({calls.length})</div>
            <ScrollArea className="flex-1">
              <div className="p-3 space-y-2" data-testid="gt-calls">
                {calls.length === 0 ? (
                  <div className="text-[11px] text-muted-foreground text-center py-10">Aucun appel enregistré. Le démon suit le canal de contrôle et enregistre les appels vocaux.</div>
                ) : calls.map((c, i) => (
                  <div key={c.id || i} data-testid={`gt-call-${c.id || i}`} className="border border-border rounded-sm p-2 bg-surface space-y-1">
                    <div className="flex items-center gap-2 text-[11px] mono">
                      <span className="text-foreground font-semibold truncate max-w-[140px]">{c.talkgroup_alias || c.talkgroup || c.tg || "TG ?"}</span>
                      {c.protocol && <span className="text-primary">{c.protocol}</span>}
                      {(c.source || c.radio_id || c.src) && <span className="text-signal-active">RID {c.source || c.radio_id || c.src}</span>}
                      <span className="text-muted-foreground ml-auto">{c.freq_mhz || c.frequency || ""}</span>
                    </div>
                    {c.id != null && <audio controls preload="none" src={api.gophertrunkAudioUrl(c.id)} className="w-full h-8" data-testid={`gt-audio-${c.id || i}`} />}
                  </div>
                ))}
              </div>
            </ScrollArea>
          </div>
        </div>
      )}
    </div>
  );
}
