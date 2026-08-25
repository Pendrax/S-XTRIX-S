import React, { useState, useMemo, useRef, useEffect } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useSession } from "@/context/SessionContext";
import { EmptyState } from "@/components/common";
import { MapView } from "@/components/MapView";
import { CellDetailPanel } from "@/components/CellDetailPanel";
import { operatorColor, confidenceColor, fmtDbm, threatColor, THREAT_META } from "@/lib/format";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Slider } from "@/components/ui/slider";
import { ScrollArea } from "@/components/ui/scroll-area";
import { MapPinPlus, MagnifyingGlass, NavigationArrow, ArrowsClockwise, WarningCircle } from "@phosphor-icons/react";
import { toast } from "sonner";

const OPERATORS = ["Orange", "SFR", "Free Mobile", "Bouygues Telecom"];
const LEVEL_ORDER = ["critique", "eleve", "moyen", "faible", "aucun"];

function haversine(a, b, c, d) {
  const R = 6371000, p1 = a * Math.PI / 180, p2 = c * Math.PI / 180;
  const dp = (c - a) * Math.PI / 180, dl = (d - b) * Math.PI / 180;
  const x = Math.sin(dp / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(x));
}

export default function MapCells() {
  const { active } = useSession();
  const id = active?.id;
  const qc = useQueryClient();
  const [operator, setOperator] = useState("all");
  const [status, setStatus] = useState("all");
  const [minConf, setMinConf] = useState(0);
  const [q, setQ] = useState("");
  const [selected, setSelected] = useState(null);
  const [panelOpen, setPanelOpen] = useState(false);
  const [center, setCenter] = useState(null);
  const [addPt, setAddPt] = useState({ lat: "", lon: "", name: "" });
  const [colorMode, setColorMode] = useState("threat");
  const [sweepOnly, setSweepOnly] = useState(false);

  // Real-time GPS
  const [gpsOn, setGpsOn] = useState(false);
  const [autoRecord, setAutoRecord] = useState(true);
  const [livePos, setLivePos] = useState(null);
  const [gpsTrack, setGpsTrack] = useState([]);
  const watchId = useRef(null);
  const lastRec = useRef({ t: 0, lat: null, lon: null });
  const gpsWarned = useRef(false);
  const [gpsdMode, setGpsdMode] = useState(false);

  const params = { session_id: id };
  if (operator !== "all") params.operator = operator;
  if (status !== "all") params.status = status;
  if (minConf > 0) params.min_confidence = minConf;
  if (q) params.q = q;

  const { data: cells = [] } = useQuery({
    queryKey: ["cells", id, operator, status, minConf, q],
    queryFn: () => api.cells(params), enabled: !!id, refetchInterval: 3000,
  });
  const { data: points = [] } = useQuery({
    queryKey: ["points", id], queryFn: () => api.getPoints(id), enabled: !!id, refetchInterval: 5000,
  });
  const { data: sweep } = useQuery({
    queryKey: ["sweep", id], queryFn: () => api.sweepStatus(id), enabled: !!id, refetchInterval: 1500,
  });
  const { data: threatData } = useQuery({
    queryKey: ["threats", id], queryFn: () => api.sessionThreats(id), enabled: !!id, refetchInterval: 5000,
  });

  // ---- Threat colouring + live sweep discoveries ----
  const threats = threatData?.threats || [];
  const levelByKey = useMemo(
    () => Object.fromEntries(threats.map((t) => [t.cell_key, t.level])), [threats]);
  const colorByKey = useMemo(() => (colorMode === "threat"
    ? Object.fromEntries(threats.map((t) => [t.cell_key, threatColor(t.level)])) : null),
    [colorMode, threats]);
  const threatFlags = useMemo(() => (colorMode === "threat"
    ? threats.filter((t) => t.level !== "aucun" && t.est_lat).map((t) => ({
      lat: t.est_lat, lon: t.est_lon, color: threatColor(t.level), crit: t.level === "critique",
      label: THREAT_META[t.level].label, score: t.score, cell_key: t.cell_key,
      operator: t.operator, cell_id: t.cell_id, arfcn: t.arfcn,
    })) : []), [colorMode, threats]);

  const sweepHits = useMemo(() => {
    const m = {};
    (sweep?.results || []).forEach((r) => { if (r.frames) m[r.arfcn] = r; });
    return m;
  }, [sweep]);
  const cellColor = (c) => (colorMode === "threat"
    ? threatColor(levelByKey[c.cell_key]) : operatorColor(c.operator));
  const sweepCells = useMemo(() => {
    const since = (sweep?.started_at || 0) - 5;
    return cells.filter((c) => sweepHits[c.arfcn] && c.last_seen
      && new Date(c.last_seen).getTime() / 1000 >= since);
  }, [cells, sweepHits, sweep?.started_at]);
  const shownCells = sweepOnly ? sweepCells : cells;
  const sweepKeys = useMemo(() => new Set(sweepCells.map((c) => c.cell_key)), [sweepCells]);
  const pings = useMemo(() => {
    const now = Date.now() / 1000;
    return sweepCells
      .filter((c) => c.est_lat && c.est_lon && now - (sweepHits[c.arfcn]?.last_visit || 0) < 45)
      .map((c) => ({ cell_key: c.cell_key, lat: c.est_lat, lon: c.est_lon, color: cellColor(c) }));
  }, [sweepCells, sweepHits, colorMode, levelByKey]); // eslint-disable-line
  const sweepNoPos = sweepCells.filter((c) => !c.est_lat).length;
  const sweepRunning = !!sweep?.running;

  const addPointM = useMutation({
    mutationFn: (b) => api.addPoint(b),
    onSuccess: () => { toast.success("Point de mesure ajouté"); qc.invalidateQueries({ queryKey: ["points", id] }); setAddPt({ lat: "", lon: "", name: "" }); },
  });

  const open = (key) => {
    setSelected(key); setPanelOpen(true);
    const c = cells.find((x) => x.cell_key === key);
    if (c?.est_lat) setCenter([c.est_lat, c.est_lon]);
  };

  const submitPoint = () => {
    if (!addPt.lat || !addPt.lon) return toast.error("Coordonnées requises");
    addPointM.mutate({ session_id: id, name: addPt.name || "Point de mesure", lat: parseFloat(addPt.lat), lon: parseFloat(addPt.lon), source: "manual" });
  };

  // ---- Real-time GPS ----
  const onLivePos = (lat, lon, accuracy, source) => {
    setLivePos({ lat, lon, accuracy, source });
    setGpsTrack((t) => (t.length && haversine(t[t.length - 1].lat, t[t.length - 1].lon, lat, lon) < 3
      ? t : [...t.slice(-250), { lat, lon }]));
    if (!autoRecord || !id) return;
    const now = Date.now();
    const moved = lastRec.current.lat == null ? Infinity
      : haversine(lastRec.current.lat, lastRec.current.lon, lat, lon);
    if (moved > 25 || now - lastRec.current.t > 12000) {
      lastRec.current = { t: now, lat, lon };
      api.addPoint({ session_id: id, name: "Trajet GPS", lat, lon, source: "gps", accuracy_m: accuracy })
        .then(() => qc.invalidateQueries({ queryKey: ["points", id] })).catch(() => {});
    }
  };

  useEffect(() => {
    if (!gpsOn) {
      if (watchId.current != null && navigator.geolocation) navigator.geolocation.clearWatch(watchId.current);
      watchId.current = null; gpsWarned.current = false; setGpsdMode(false); setLivePos(null); setGpsTrack([]);
      return;
    }
    if (navigator.geolocation) {
      watchId.current = navigator.geolocation.watchPosition(
        (p) => onLivePos(p.coords.latitude, p.coords.longitude, p.coords.accuracy, "device"),
        (err) => {
          setGpsdMode(true);
          if (err.code === 1 && !gpsWarned.current) {
            gpsWarned.current = true;
            toast.message("GPS navigateur refusé — bascule sur gpsd local");
          }
        },
        { enableHighAccuracy: true, maximumAge: 2000, timeout: 10000 }
      );
    } else {
      setGpsdMode(true);
    }
    return () => {
      if (watchId.current != null && navigator.geolocation) navigator.geolocation.clearWatch(watchId.current);
      watchId.current = null;
    };
  }, [gpsOn]); // eslint-disable-line

  const { data: gpsd } = useQuery({
    queryKey: ["gpsd"], queryFn: api.gpsLive,
    enabled: gpsOn && gpsdMode, refetchInterval: 3000,
  });
  useEffect(() => {
    if (gpsd?.available) onLivePos(gpsd.lat, gpsd.lon, gpsd.accuracy_m, "gpsd");
  }, [gpsd]); // eslint-disable-line

  // A cell can only be placed on the map if a measurement point exists: turn the
  // live position on by itself as soon as a sweep starts (no coordinate is ever invented).
  const gpsAutoArmed = useRef(false);
  useEffect(() => {
    if (!sweepRunning) { gpsAutoArmed.current = false; return; }
    if (!gpsOn && !gpsAutoArmed.current) {
      gpsAutoArmed.current = true;
      setGpsOn(true);
      toast.message("Position temps réel activée — sans elle les cellules découvertes n'ont pas de position");
    }
  }, [sweepRunning]); // eslint-disable-line

  const mapCenter = useMemo(() => center, [center]);

  if (!active) return <EmptyState />;

  return (
    <div className="flex h-full">
      {/* Left panel */}
      <div className="w-72 shrink-0 border-r border-border bg-surface flex flex-col min-h-0">
        <div className="p-3 space-y-2.5 border-b border-border">
          <div className="relative">
            <MagnifyingGlass size={14} className="absolute left-2 top-2.5 text-muted-foreground" />
            <Input data-testid="cell-search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="CID, LAC, opérateur…"
              className="h-8 pl-7 bg-surface-elevated border-border rounded-sm text-xs" />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <Select value={operator} onValueChange={setOperator}>
              <SelectTrigger data-testid="filter-operator" className="h-8 bg-surface-elevated border-border rounded-sm text-xs"><SelectValue /></SelectTrigger>
              <SelectContent className="bg-surface-elevated border-border">
                <SelectItem value="all">Tous opérateurs</SelectItem>
                {OPERATORS.map((o) => <SelectItem key={o} value={o}>{o}</SelectItem>)}
              </SelectContent>
            </Select>
            <Select value={status} onValueChange={setStatus}>
              <SelectTrigger data-testid="filter-status" className="h-8 bg-surface-elevated border-border rounded-sm text-xs"><SelectValue /></SelectTrigger>
              <SelectContent className="bg-surface-elevated border-border">
                <SelectItem value="all">Tout statut</SelectItem>
                <SelectItem value="active">Active</SelectItem>
                <SelectItem value="lost">Perdue</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div>
            <div className="flex justify-between text-[10px] text-muted-foreground mb-1">
              <span>Confiance min.</span><span className="mono">{(minConf * 100).toFixed(0)}%</span>
            </div>
            <Slider data-testid="filter-confidence" value={[minConf]} onValueChange={(v) => setMinConf(v[0])} min={0} max={0.95} step={0.05} />
          </div>
          <div className="flex items-center gap-1" data-testid="color-mode">
            <span className="text-[10px] uppercase tracking-wider text-muted-foreground mr-auto">Couleur</span>
            {[["threat", "Menace"], ["operator", "Opérateur"]].map(([v, l]) => (
              <button key={v} data-testid={`color-mode-${v}`} onClick={() => setColorMode(v)}
                className={`text-[10px] px-2 py-0.5 rounded-sm border transition-colors ${colorMode === v
                  ? "border-signal-active text-signal-active bg-signal-active/10"
                  : "border-border text-muted-foreground hover:text-foreground"}`}>
                {l}
              </button>
            ))}
          </div>
          <label className="flex items-center gap-2 text-[10px] text-muted-foreground cursor-pointer">
            <Switch checked={sweepOnly} onCheckedChange={setSweepOnly} className="scale-90"
              data-testid="sweep-only-toggle" />
            <ArrowsClockwise size={12} className={sweepRunning ? "text-signal-active animate-spin" : ""} />
            Découvertes du balayage ({sweepCells.length})
          </label>
        </div>

        <ScrollArea className="flex-1">
          <div className="p-2 space-y-1" data-testid="cell-list">
            {shownCells.length === 0 && (
              <div className="text-xs text-muted-foreground text-center py-6">
                {sweepOnly ? "Aucune découverte du balayage" : "Aucune cellule"}
              </div>
            )}
            {shownCells.map((c) => (
              <button key={c.cell_key} data-testid={`cell-item-${c.cell_key}`} onClick={() => open(c.cell_key)}
                className="w-full text-left px-2 py-1.5 rounded-sm hover:bg-white/5 border border-transparent hover:border-border transition-colors">
                <div className="flex items-center gap-2">
                  <span className="w-2 h-2 rounded-full shrink-0" style={{ background: cellColor(c) }} />
                  <span className="text-xs font-medium truncate">{c.operator}</span>
                  {sweepKeys.has(c.cell_key) && (
                    <span className="text-[9px] mono px-1 rounded-sm border border-signal-active/40 text-signal-active shrink-0"
                      data-testid={`cell-sweep-badge-${c.cell_key}`}>BAL</span>
                  )}
                  <span className={`ml-auto text-[9px] mono px-1 rounded-sm ${c.status === "active" ? "text-signal-trusted" : "text-signal-alert"}`}>
                    {c.status === "active" ? "●" : "○"}
                  </span>
                </div>
                <div className="flex items-center gap-2 mono text-[10px] text-muted-foreground mt-0.5">
                  <span>CID {c.cell_id}</span>
                  <span>A{c.arfcn}</span>
                  <span>{fmtDbm(c.avg_power)}</span>
                  {colorMode === "threat" && levelByKey[c.cell_key] ? (
                    <span className="ml-auto" style={{ color: threatColor(levelByKey[c.cell_key]) }}>
                      {THREAT_META[levelByKey[c.cell_key]].label}
                    </span>
                  ) : (
                    <span className="ml-auto" style={{ color: confidenceColor(c.confidence) }}>{(c.confidence * 100).toFixed(0)}%</span>
                  )}
                </div>
              </button>
            ))}
          </div>
        </ScrollArea>

        <div className="p-3 border-t border-border space-y-2">
          <span className="text-[10px] uppercase tracking-wider text-muted-foreground flex items-center gap-1"><MapPinPlus size={13} /> Ajouter point de mesure</span>
          <div className="grid grid-cols-2 gap-2">
            <Input data-testid="add-point-lat" value={addPt.lat} onChange={(e) => setAddPt({ ...addPt, lat: e.target.value })} placeholder="lat" className="h-7 bg-surface-elevated border-border rounded-sm mono text-xs" />
            <Input data-testid="add-point-lon" value={addPt.lon} onChange={(e) => setAddPt({ ...addPt, lon: e.target.value })} placeholder="lon" className="h-7 bg-surface-elevated border-border rounded-sm mono text-xs" />
          </div>
          <Input data-testid="add-point-name" value={addPt.name} onChange={(e) => setAddPt({ ...addPt, name: e.target.value })} placeholder="nom (optionnel)" className="h-7 bg-surface-elevated border-border rounded-sm text-xs" />
          <Button data-testid="add-point-btn" size="sm" onClick={submitPoint} className="w-full h-7 rounded-sm text-xs">Ajouter</Button>
        </div>
      </div>

      {/* Map */}
      <div className="flex-1 relative min-w-0">
        <MapView cells={shownCells} points={points} onSelect={open} center={mapCenter}
          livePos={livePos} gpsTrack={gpsTrack} follow={gpsOn}
          colorByKey={colorByKey} threatFlags={threatFlags} pings={pings} />

        {/* Real-time GPS control */}
        <div className="absolute top-3 left-14 z-[500] bg-black/70 backdrop-blur-md border border-border rounded-sm px-3 py-2.5 w-56" data-testid="gps-control">
          <div className="flex items-center gap-2">
            <NavigationArrow size={15} weight={gpsOn ? "fill" : "regular"} className={gpsOn ? "text-signal-active" : "text-muted-foreground"} />
            <span className="text-xs font-medium flex-1">Position temps réel</span>
            <Switch data-testid="gps-toggle" checked={gpsOn} onCheckedChange={setGpsOn} />
          </div>
          {gpsOn && (
            <div className="mt-2 space-y-1.5">
              <div className="flex items-center justify-between text-[10px]">
                <span className="text-muted-foreground">Enregistrer le trajet</span>
                <Switch data-testid="autorecord-toggle" checked={autoRecord} onCheckedChange={setAutoRecord} className="scale-90" />
              </div>
              <div className="mono text-[10px] text-muted-foreground leading-relaxed" data-testid="gps-readout">
                {livePos ? (
                  <>
                    <span className="text-signal-active">{livePos.lat.toFixed(6)}, {livePos.lon.toFixed(6)}</span><br />
                    {livePos.accuracy ? `±${Math.round(livePos.accuracy)} m` : ""} · src {livePos.source} · {gpsTrack.length} pts
                  </>
                ) : "Acquisition du signal GPS…"}
              </div>
            </div>
          )}
        </div>

        <div className="absolute top-3 right-3 z-[500] bg-black/60 backdrop-blur-md border border-border rounded-sm px-3 py-2 text-[10px] mono text-muted-foreground pointer-events-none">
          {shownCells.length} cellules · {points.length} points · taille = confiance
          {colorMode === "threat" ? " · couleur = menace" : " · couleur = opérateur"}
        </div>

        {/* Live sweep banner (read-only) */}
        {(sweepRunning || sweepCells.length > 0) && (
          <div className="absolute bottom-3 left-3 z-[500] bg-black/70 backdrop-blur-md border border-border rounded-sm px-3 py-2.5 w-[290px]"
            data-testid="map-sweep-banner">
            <div className="flex items-center gap-2">
              <ArrowsClockwise size={14} className={sweepRunning ? "text-signal-active animate-spin" : "text-muted-foreground"} />
              <span className="text-xs font-medium flex-1">Balayage en direct</span>
              <span className="text-[10px] mono text-muted-foreground" data-testid="map-sweep-state">
                {sweepRunning ? `tour ${(sweep?.cycles || 0) + 1}` : "arrêté"}
              </span>
            </div>
            {sweep?.current && (
              <>
                <div className="mt-1.5 flex items-center gap-2 text-[10px] mono">
                  <span className="text-signal-active">ARFCN {sweep.current.arfcn}</span>
                  <span className="text-muted-foreground">{sweep.current.freq_mhz} MHz</span>
                  <span className={sweep.current.frames ? "text-signal-trusted" : "text-muted-foreground"}>
                    {sweep.current.frames} trame(s)
                  </span>
                  <span className="ml-auto text-muted-foreground">
                    {(sweep.index ?? 0) + 1}/{sweep.queue_len}
                  </span>
                </div>
                <div className="mt-1 h-1 bg-surface-elevated rounded-sm overflow-hidden">
                  <div className="h-full bg-signal-active transition-all duration-500"
                    style={{ width: `${Math.min(100, Math.round((sweep.current.elapsed_s / (sweep.current.dwell_s || 1)) * 100))}%` }} />
                </div>
              </>
            )}
            <div className="mt-1.5 text-[10px] mono text-muted-foreground">
              {sweepCells.length} cellule(s) découverte(s) · {Object.keys(sweepHits).length} ARFCN actifs
            </div>
            {sweepNoPos > 0 && (
              <div className="mt-1.5 flex items-start gap-1.5 text-[10px] leading-snug text-signal-warning"
                data-testid="map-sweep-nopos">
                <WarningCircle size={13} className="mt-0.5 shrink-0" />
                <span className="flex-1">
                  {sweepNoPos} cellule(s) découverte(s) sans position — aucune coordonnée n'est inventée.
                </span>
                {!gpsOn && (
                  <Button size="sm" data-testid="map-sweep-gps-btn" onClick={() => setGpsOn(true)}
                    className="h-6 px-2 rounded-sm text-[10px] shrink-0">Activer</Button>
                )}
              </div>
            )}
          </div>
        )}

        {/* Threat colour legend */}
        {colorMode === "threat" && (
          <div className="absolute bottom-8 right-3 z-[500] bg-black/70 backdrop-blur-md border border-border rounded-sm px-2.5 py-2 space-y-1"
            data-testid="map-threat-legend">
            <div className="text-[9px] uppercase tracking-wider text-muted-foreground">Niveau de menace</div>
            {LEVEL_ORDER.map((l) => (
              <div key={l} className="flex items-center gap-1.5 text-[10px] mono text-muted-foreground">
                <span className="w-2 h-2 rounded-full" style={{ background: THREAT_META[l].color }} />
                {THREAT_META[l].label}
              </div>
            ))}
          </div>
        )}
      </div>

      <CellDetailPanel cellKey={selected} open={panelOpen} onOpenChange={setPanelOpen} />
    </div>
  );
}
