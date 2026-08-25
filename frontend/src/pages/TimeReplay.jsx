import React, { useState, useEffect, useMemo, useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useSession } from "@/context/SessionContext";
import { MapView } from "@/components/MapView";
import { operatorColor, threatColor, THREAT_META, fmtTime, fmtDate } from "@/lib/format";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Button } from "@/components/ui/button";
import { Slider } from "@/components/ui/slider";
import { Play, Pause, ArrowCounterClockwise, FilmSlate, Broadcast } from "@phosphor-icons/react";

const SPEEDS = [1, 2, 4];
const BASE_MS = 22000; // full replay duration at x1
const STEP_MS = 60;

export default function TimeReplay() {
  const { active } = useSession();
  const [scope, setScope] = useState("all"); // "all" | "session"
  const effScope = active?.id ? scope : "all";

  const { data } = useQuery({
    queryKey: ["timeline", effScope, active?.id],
    queryFn: () => (effScope === "session" ? api.sessionTimeline(active.id) : api.timelineAll()),
    refetchInterval: 15000,
  });

  const cells = useMemo(() => data?.cells || [], [data]);
  const activity = data?.activity || [];
  const startE = data?.start_epoch ?? null;
  const endE = data?.end_epoch ?? null;
  const hasSpan = startE != null && endE != null && endE > startE;

  const [t, setT] = useState(1); // 0..1 progress
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const dataKey = `${effScope}-${startE}-${endE}-${cells.length}`;
  const lastKey = useRef(null);

  // reset to full when a new dataset arrives
  useEffect(() => {
    if (lastKey.current !== dataKey) { lastKey.current = dataKey; setT(1); setPlaying(false); }
  }, [dataKey]);

  useEffect(() => {
    if (!playing) return undefined;
    const id = setInterval(() => {
      setT((prev) => {
        const nx = prev + (STEP_MS / BASE_MS) * speed;
        if (nx >= 1) return 1;
        return nx;
      });
    }, STEP_MS);
    return () => clearInterval(id);
  }, [playing, speed]);

  useEffect(() => { if (t >= 1 && playing) setPlaying(false); }, [t, playing]);

  const currentEpoch = hasSpan ? startE + t * (endE - startE) : endE;
  const currentIso = currentEpoch ? new Date(currentEpoch * 1000).toISOString() : null;

  const revealed = useMemo(() => {
    if (!hasSpan) return cells;
    return cells.filter((c) => c.first_epoch != null && c.first_epoch <= currentEpoch + 1e-6);
  }, [cells, currentEpoch, hasSpan]);

  const revealedByTime = useMemo(
    () => [...revealed].sort((a, b) => (b.first_epoch || 0) - (a.first_epoch || 0)),
    [revealed]);

  const cellsForMap = useMemo(
    () => revealed.filter((c) => c.lat != null).map((c) => ({
      ...c, cell_key: c.cell_key, est_lat: c.lat, est_lon: c.lon,
      status: "active", confidence: 0.5,
    })), [revealed]);
  const colorByKey = useMemo(
    () => Object.fromEntries(revealed.map((c) => [c.cell_key, threatColor(c.level)])), [revealed]);
  const threatFlags = useMemo(
    () => revealed.filter((c) => c.lat != null && c.level !== "aucun").map((c) => ({
      lat: c.lat, lon: c.lon, color: threatColor(c.level), crit: c.level === "critique",
      label: THREAT_META[c.level].label, score: c.score, cell_key: c.cell_key,
      operator: c.operator, cell_id: c.cell_id, arfcn: c.arfcn,
    })), [revealed]);

  const maxAct = Math.max(1, ...activity.map((a) => a.count));
  const curBucket = hasSpan ? t * (data?.buckets || activity.length) : (activity.length);

  const restart = () => { setT(0); setPlaying(true); };
  const togglePlay = () => { if (t >= 1) { setT(0); setPlaying(true); } else setPlaying((p) => !p); };

  return (
    <div className="flex flex-col h-full">
      {/* Banner */}
      <div className="shrink-0 flex items-center gap-3 px-4 py-2.5 border-b border-border bg-surface">
        <FilmSlate size={18} className="text-signal-active shrink-0" />
        <div className="flex items-center gap-1 bg-surface-elevated rounded-sm p-0.5 border border-border" data-testid="replay-scope">
          <button data-testid="scope-all" onClick={() => setScope("all")}
            className={`text-[11px] px-2.5 py-1 rounded-sm transition-colors ${effScope === "all" ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground"}`}>
            Toutes sessions
          </button>
          <button data-testid="scope-session" onClick={() => setScope("session")} disabled={!active?.id}
            className={`text-[11px] px-2.5 py-1 rounded-sm transition-colors disabled:opacity-40 ${effScope === "session" ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground"}`}>
            Session active
          </button>
        </div>
        <div className="ml-auto flex items-center gap-4 text-[11px] mono text-muted-foreground" data-testid="replay-status">
          <span><span className="text-signal-active font-semibold">{revealed.length}</span>/{cells.length} cellules</span>
          <span className="text-foreground/80">{currentIso ? fmtDate(currentIso) : "—"}</span>
        </div>
      </div>

      <div className="flex flex-1 min-h-0">
        {/* Map */}
        <div className="flex-1 relative min-w-0">
          <MapView cells={cellsForMap} colorByKey={colorByKey} threatFlags={threatFlags} />
          <div className="absolute top-3 right-3 z-[500] bg-black/70 backdrop-blur-md border border-border rounded-sm px-3 py-2 text-[10px] mono text-muted-foreground pointer-events-none space-y-0.5">
            <div className="text-foreground/80 mb-0.5">Rejeu au fil du temps</div>
            {data && data.positioned === 0 && cellsForMap.length === 0 && (
              <div className="text-signal-unknown max-w-[180px] leading-relaxed">Aucune position géographique dans ces données — suivez l'apparition dans le panneau et l'histogramme.</div>
            )}
          </div>
        </div>

        {/* Right panel: cells appearing over time */}
        <div className="w-[380px] shrink-0 border-l border-border bg-surface flex flex-col min-h-0">
          <div className="px-3 py-2 border-b border-border text-xs font-semibold uppercase tracking-wide text-muted-foreground shrink-0">
            Apparition des cellules
          </div>
          <ScrollArea className="flex-1">
            <div className="p-2 space-y-1.5" data-testid="replay-list">
              {revealedByTime.length === 0 && (
                <div className="text-xs text-muted-foreground text-center py-10 px-4 leading-relaxed">
                  {cells.length === 0
                    ? <>Aucune détection à rejouer.<br />Synchronisez <b>S XTRIX S</b> ou importez une capture.</>
                    : "Déplacez le curseur ou lancez la lecture pour voir apparaître les cellules."}
                </div>
              )}
              {revealedByTime.map((c) => {
                const m = THREAT_META[c.level] || THREAT_META.aucun;
                return (
                  <div key={c.cell_key} data-testid={`replay-cell-${c.cell_key}`}
                    className="rounded-sm border border-border bg-surface-elevated px-2.5 py-1.5"
                    style={{ borderLeft: `3px solid ${m.color}` }}>
                    <div className="flex items-center gap-2">
                      <span className="w-2 h-2 rounded-full" style={{ background: operatorColor(c.operator) }} />
                      <span className="text-xs font-medium">{c.operator}</span>
                      <span className="ml-auto text-[10px] mono font-semibold px-1.5 py-0.5 rounded-sm"
                        style={{ color: m.color, background: `${m.color}18` }}>{m.label}</span>
                    </div>
                    <div className="mono text-[10px] text-muted-foreground mt-0.5">
                      CID {c.cell_id} · LAC {c.lac} · A{c.arfcn} · vu {fmtTime(c.first_seen)}
                    </div>
                  </div>
                );
              })}
            </div>
          </ScrollArea>
        </div>
      </div>

      {/* Bottom control bar */}
      <div className="shrink-0 border-t border-border bg-surface px-4 py-3">
        <div className="flex items-center gap-3">
          <Button data-testid="replay-play" size="icon" onClick={togglePlay} disabled={!hasSpan}
            className="h-9 w-9 rounded-full shrink-0">
            {playing ? <Pause size={16} weight="fill" /> : <Play size={16} weight="fill" />}
          </Button>
          <Button data-testid="replay-restart" size="icon" variant="outline" onClick={restart} disabled={!hasSpan}
            className="h-9 w-9 rounded-full shrink-0 border-border bg-surface-elevated">
            <ArrowCounterClockwise size={15} />
          </Button>

          {/* Activity histogram + slider */}
          <div className="flex-1 min-w-0">
            <div className="flex items-end gap-[2px] h-8 mb-1" data-testid="replay-histogram">
              {activity.map((a) => (
                <div key={a.i} className="flex-1 rounded-t-sm transition-colors"
                  style={{
                    height: `${Math.max(6, (a.count / maxAct) * 100)}%`,
                    background: a.i <= curBucket ? "#22d3ee" : "#3f3f46",
                    opacity: a.i <= curBucket ? 0.9 : 0.5,
                  }} />
              ))}
            </div>
            <Slider data-testid="replay-slider" value={[Math.round(t * 1000)]} min={0} max={1000} step={1}
              disabled={!hasSpan}
              onValueChange={(v) => { setPlaying(false); setT(v[0] / 1000); }} />
          </div>

          {/* Speed */}
          <div className="flex items-center gap-1 bg-surface-elevated rounded-sm p-0.5 border border-border shrink-0" data-testid="replay-speed">
            {SPEEDS.map((s) => (
              <button key={s} data-testid={`speed-${s}`} onClick={() => setSpeed(s)}
                className={`text-[11px] mono px-2 py-1 rounded-sm transition-colors ${speed === s ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground"}`}>
                ×{s}
              </button>
            ))}
          </div>
        </div>
        <div className="flex items-center gap-2 mt-1.5 text-[10px] mono text-muted-foreground">
          <Broadcast size={11} />
          <span>{data?.start ? fmtDate(data.start) : "—"}</span>
          <span className="flex-1 border-t border-border/50 mx-1" />
          <span>{data?.end ? fmtDate(data.end) : "—"}</span>
        </div>
      </div>
    </div>
  );
}
