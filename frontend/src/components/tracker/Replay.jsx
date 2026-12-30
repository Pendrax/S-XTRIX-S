import React, { useEffect, useMemo, useState } from "react";
import { CircleMarker, Polyline, Tooltip, useMap } from "react-leaflet";
import { Slider } from "@/components/ui/slider";
import {
  Play, Pause, ArrowCounterClockwise, ArrowsClockwise, EyeSlash,
} from "@phosphor-icons/react";

export const REPLAY_WINDOWS = [
  { h: 1, label: "1 h" }, { h: 6, label: "6 h" }, { h: 24, label: "24 h" }, { h: 168, label: "7 j" },
];
export const REPLAY_SPEEDS = [10, 60, 600, 3600];
const TRAIL_POINTS = 40;
const TRAIL_OPACITY = [0.15, 0.3, 0.5, 0.75];
const BINS = 90;

const fmtFull = (ts) => new Date(ts * 1000).toLocaleString("fr-FR", {
  day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit",
});

function distM(a, b) {
  const r = 6371000;
  const p1 = (a[1] * Math.PI) / 180;
  const p2 = (b[1] * Math.PI) / 180;
  const dp = p2 - p1;
  const dl = ((b[2] - a[2]) * Math.PI) / 180;
  const h = Math.sin(dp / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) ** 2;
  return 2 * r * Math.asin(Math.min(1, Math.sqrt(h)));
}

// Where every recorded track was at `cursor` (between two real consecutive fixes).
export function replayAt(tracks, cursor, staleS) {
  const out = [];
  for (const t of tracks) {
    const p = t.points;
    if (!p.length || cursor < p[0][0]) continue;
    let lo = 0;
    let hi = p.length - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (p[mid][0] <= cursor) lo = mid; else hi = mid - 1;
    }
    const a = p[lo];
    const b = p[lo + 1];
    const linked = b && b[0] > a[0] && b[0] - a[0] <= staleS;
    if (!linked && cursor - a[0] > staleS) continue;
    let lat = a[1];
    let lon = a[2];
    let speed = 0;
    if (linked) {
      const f = (cursor - a[0]) / (b[0] - a[0]);
      lat = a[1] + (b[1] - a[1]) * f;
      lon = a[2] + (b[2] - a[2]) * f;
      speed = distM(a, b) / (b[0] - a[0]);
    }
    let from = lo;
    while (from > 0 && lo - from < TRAIL_POINTS && p[from][0] - p[from - 1][0] <= staleS) from -= 1;
    const trail = p.slice(from, lo + 1).map((q) => [q[1], q[2]]);
    trail.push([lat, lon]);
    out.push({
      id: t.id, kind: t.kind, label: t.label, source: t.source, severity: t.severity || "info",
      lat, lon, trail, speed_kmh: Math.round(speed * 36) / 10, fix_ts: a[0],
    });
  }
  return out;
}

export function useReplay(history, enabled) {
  const first = history?.first_ts ?? null;
  const last = history?.last_ts ?? null;
  const range = useMemo(
    () => (first != null && last != null ? { start: first, end: Math.max(last, first + 1) } : null),
    [first, last]
  );
  const [cursor, setCursor] = useState(null);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(60);

  useEffect(() => {
    if (!range) { setCursor(null); setPlaying(false); return; }
    setCursor((c) => (c == null || c < range.start || c > range.end ? range.start : c));
  }, [range]);

  useEffect(() => { if (!enabled) setPlaying(false); }, [enabled]);

  useEffect(() => {
    if (!enabled || !playing || !range) return undefined;
    let prev = performance.now();
    const id = setInterval(() => {
      const now = performance.now();
      const dt = (now - prev) / 1000;
      prev = now;
      setCursor((c) => Math.min(range.end, (c ?? range.start) + dt * speed));
    }, 100);
    return () => clearInterval(id);
  }, [enabled, playing, speed, range]);

  useEffect(() => {
    if (playing && range && cursor != null && cursor >= range.end) setPlaying(false);
  }, [playing, range, cursor]);

  const toggle = () => {
    if (!range) return;
    if (!playing && cursor >= range.end) setCursor(range.start);
    setPlaying((p) => !p);
  };
  const restart = () => { if (range) setCursor(range.start); };
  return { range, cursor, playing, speed, setSpeed, toggle, restart, seek: setCursor };
}

export function ReplayFit({ history }) {
  const map = useMap();
  useEffect(() => {
    const pts = (history?.tracks || []).flatMap((t) => t.points.map((p) => [p[1], p[2]]));
    if (pts.length) map.fitBounds(pts, { padding: [40, 40], maxZoom: 15 });
  }, [history, map]);
  return null;
}

function GradedTrail({ trail, color }) {
  if (trail.length < 2) return null;
  const n = TRAIL_OPACITY.length;
  const step = Math.max(1, Math.ceil((trail.length - 1) / n));
  const segs = [];
  for (let i = 0, k = 0; i < trail.length - 1; i += step, k += 1) {
    segs.push(
      <Polyline key={k} positions={trail.slice(i, i + step + 1)} interactive={false}
        pathOptions={{ color, weight: 2, opacity: TRAIL_OPACITY[Math.min(n - 1, n - Math.ceil((trail.length - 1 - i) / step))] }} />
    );
  }
  return <>{segs}</>;
}

export function ReplayLayer({ tracks, colorOf, selectedId, onSelect }) {
  return tracks.map((t) => {
    const col = colorOf(t);
    return (
      <React.Fragment key={t.id}>
        <GradedTrail trail={t.trail} color={col} />
        {t.id === selectedId && (
          <CircleMarker center={[t.lat, t.lon]} radius={15} interactive={false}
            pathOptions={{ color: col, fillColor: "transparent", weight: 1.5, dashArray: "3 3" }} />
        )}
        <CircleMarker center={[t.lat, t.lon]} radius={t.severity === "critical" ? 9 : 7}
          pathOptions={{ color: col, fillColor: col, fillOpacity: 0.75, weight: 2 }}
          eventHandlers={{ click: () => onSelect(t.id) }}>
          <Tooltip direction="top" offset={[0, -8]} opacity={0.9}>{t.label}</Tooltip>
        </CircleMarker>
      </React.Fragment>
    );
  });
}

function activity(tracks, range) {
  const bins = new Array(BINS).fill(0);
  if (!range) return bins;
  const span = range.end - range.start;
  (tracks || []).forEach((t) => t.points.forEach((p) => {
    bins[Math.min(BINS - 1, Math.max(0, Math.floor(((p[0] - range.start) / span) * BINS)))] += 1;
  }));
  return bins;
}

const chip = (on) => `px-2 py-1 rounded-sm border transition-colors ${on
  ? "border-primary text-primary" : "border-border text-muted-foreground hover:text-foreground"}`;

export function ReplayBar({ history, replay, hours, onHours, loading, onReload, onHide, hiding, shown }) {
  const { range, cursor, playing, speed } = replay;
  const [armed, setArmed] = useState(false);
  const bins = useMemo(() => activity(history?.tracks, range), [history, range]);
  const max = Math.max(1, ...bins);

  useEffect(() => {
    if (!armed) return undefined;
    const t = setTimeout(() => setArmed(false), 4000);
    return () => clearTimeout(t);
  }, [armed]);

  return (
    <div className="shrink-0 border-t border-border bg-surface px-4 py-2 space-y-1.5" data-testid="trk-replay-bar">
      <div className="flex items-center gap-2 flex-wrap">
        <button data-testid="replay-play" onClick={replay.toggle} disabled={!range}
          title={playing ? "Pause" : "Lecture"}
          className="w-8 h-8 rounded-sm bg-primary text-primary-foreground flex items-center justify-center transition-opacity hover:opacity-90 disabled:opacity-40">
          {playing ? <Pause size={15} weight="fill" /> : <Play size={15} weight="fill" />}
        </button>
        <button data-testid="replay-restart" onClick={replay.restart} disabled={!range} title="Revenir au début"
          className="w-8 h-8 rounded-sm border border-border text-muted-foreground flex items-center justify-center transition-colors hover:text-foreground disabled:opacity-40">
          <ArrowCounterClockwise size={14} />
        </button>
        <span className="mono text-sm font-semibold tabular-nums" data-testid="replay-clock">
          {cursor != null ? fmtFull(cursor) : "—"}
        </span>
        <span className="text-[10px] mono text-muted-foreground" data-testid="replay-shown">{shown} piste(s) à l'écran</span>
        <div className="ml-auto flex items-center gap-1 text-[10px] mono flex-wrap">
          <span className="text-muted-foreground mr-1">Vitesse</span>
          {REPLAY_SPEEDS.map((s) => (
            <button key={s} data-testid={`replay-speed-${s}`} onClick={() => replay.setSpeed(s)} className={chip(speed === s)}>×{s}</button>
          ))}
          <span className="text-muted-foreground ml-3 mr-1">Période</span>
          {REPLAY_WINDOWS.map((w) => (
            <button key={w.h} data-testid={`replay-window-${w.h}`} onClick={() => onHours(w.h)} className={chip(hours === w.h)}>{w.label}</button>
          ))}
          <button data-testid="replay-reload" onClick={onReload} title="Recharger l'historique"
            className="ml-2 w-7 h-7 rounded-sm border border-border text-muted-foreground flex items-center justify-center transition-colors hover:text-foreground">
            <ArrowsClockwise size={13} className={loading ? "animate-spin" : ""} />
          </button>
          <button data-testid="replay-hide" disabled={hiding || !range}
            title="Retirer l'historique du rejeu (effacement définitif automatique sous 7 jours)"
            onClick={() => { if (armed) { setArmed(false); onHide(); } else setArmed(true); }}
            className={`h-7 px-2 rounded-sm border flex items-center gap-1 transition-colors disabled:opacity-40 ${armed
              ? "border-signal-alert text-signal-alert" : "border-border text-muted-foreground hover:text-signal-alert"}`}>
            <EyeSlash size={13} /> {armed ? "Confirmer ?" : "Vider"}
          </button>
        </div>
      </div>
      {range ? (
        <>
          <div className="flex items-end gap-px h-5" data-testid="replay-activity" title="Densité des positions enregistrées">
            {bins.map((n, i) => (
              <div key={i} className="flex-1 bg-primary/40 rounded-[1px]"
                style={{ height: n ? `${Math.max(14, (n / max) * 100)}%` : 0 }} />
            ))}
          </div>
          <Slider data-testid="replay-slider" min={range.start} max={range.end} step={1}
            value={[cursor ?? range.start]} onValueChange={(v) => replay.seek(v[0])} />
          <div className="flex justify-between text-[9px] mono text-muted-foreground">
            <span data-testid="replay-start">{fmtFull(range.start)}</span>
            <span data-testid="replay-meta">
              {history.tracks.length} piste(s) · {history.points} positions réelles
              {history.truncated ? " · période tronquée aux plus récentes" : ""}
            </span>
            <span data-testid="replay-end">{fmtFull(range.end)}</span>
          </div>
        </>
      ) : (
        <div className="text-[11px] text-muted-foreground py-1" data-testid="replay-empty">
          {loading ? "Chargement de l'historique…"
            : "Aucun déplacement enregistré sur cette période. Les positions réelles des pistes sont enregistrées automatiquement dès qu'un capteur les fournit (conservation 7 jours)."}
        </div>
      )}
    </div>
  );
}
