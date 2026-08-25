import React, { useState, useMemo, useRef, useEffect } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useSession } from "@/context/SessionContext";
import { EmptyState } from "@/components/common";
import { MapView } from "@/components/MapView";
import { CellDetailPanel } from "@/components/CellDetailPanel";
import { operatorColor, confidenceColor, fmtDbm } from "@/lib/format";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Slider } from "@/components/ui/slider";
import { ScrollArea } from "@/components/ui/scroll-area";
import { MapPinPlus, MagnifyingGlass, NavigationArrow } from "@phosphor-icons/react";
import { toast } from "sonner";

const OPERATORS = ["Orange", "SFR", "Free Mobile", "Bouygues Telecom"];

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
        </div>

        <ScrollArea className="flex-1">
          <div className="p-2 space-y-1" data-testid="cell-list">
            {cells.length === 0 && <div className="text-xs text-muted-foreground text-center py-6">Aucune cellule</div>}
            {cells.map((c) => (
              <button key={c.cell_key} data-testid={`cell-item-${c.cell_key}`} onClick={() => open(c.cell_key)}
                className="w-full text-left px-2 py-1.5 rounded-sm hover:bg-white/5 border border-transparent hover:border-border transition-colors">
                <div className="flex items-center gap-2">
                  <span className="w-2 h-2 rounded-full shrink-0" style={{ background: operatorColor(c.operator) }} />
                  <span className="text-xs font-medium truncate">{c.operator}</span>
                  <span className={`ml-auto text-[9px] mono px-1 rounded-sm ${c.status === "active" ? "text-signal-trusted" : "text-signal-alert"}`}>
                    {c.status === "active" ? "●" : "○"}
                  </span>
                </div>
                <div className="flex items-center gap-2 mono text-[10px] text-muted-foreground mt-0.5">
                  <span>CID {c.cell_id}</span>
                  <span>A{c.arfcn}</span>
                  <span>{fmtDbm(c.avg_power)}</span>
                  <span className="ml-auto" style={{ color: confidenceColor(c.confidence) }}>{(c.confidence * 100).toFixed(0)}%</span>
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
        <MapView cells={cells} points={points} onSelect={open} center={mapCenter}
          livePos={livePos} gpsTrack={gpsTrack} follow={gpsOn} />

        {/* Real-time GPS control */}
        <div className="absolute top-3 left-3 z-[500] bg-black/70 backdrop-blur-md border border-border rounded-sm px-3 py-2.5 w-56" data-testid="gps-control">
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
          {cells.length} cellules · {points.length} points · taille = confiance
        </div>
      </div>

      <CellDetailPanel cellKey={selected} open={panelOpen} onOpenChange={setPanelOpen} />
    </div>
  );
}
