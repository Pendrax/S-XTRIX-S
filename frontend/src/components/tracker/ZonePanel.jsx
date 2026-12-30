import React from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  MapPinLine, Plus, Path, Trash, Target, PencilSimpleLine, Eraser,
  Circle as CircleIcon, Polygon as PolygonIcon,
} from "@phosphor-icons/react";
import { SEV_COLOR, fmtT } from "@/components/tracker/meta";

const ALERTS = { enter: "Entrée", exit: "Sortie", both: "Les deux" };
const chip = (on) => `text-[10px] mono px-2 py-0.5 rounded-sm border flex items-center gap-1 transition-colors ${on
  ? "border-primary text-primary" : "border-border text-muted-foreground hover:text-foreground"}`;

export function ZonePanel({ draft, patch, zones, events, onCreate, creating, onDelete }) {
  const isPoly = draft.shape === "polygon";
  const ready = isPoly ? !!draft.poly : !!draft.center;
  return (
    <div className="p-3 space-y-3">
      <div className="border border-border rounded-sm p-3 space-y-2" data-testid="trk-zone-builder">
        <div className="text-[10px] uppercase tracking-widest mono text-muted-foreground">Nouvelle zone d'alerte</div>
        <div className="flex items-center gap-1.5">
          <span className="text-[10px] mono text-muted-foreground w-14">Forme</span>
          <button data-testid="zone-shape-circle" onClick={() => patch({ shape: "circle", drawing: false })} className={chip(!isPoly)}>
            <CircleIcon size={11} /> Cercle
          </button>
          <button data-testid="zone-shape-polygon" onClick={() => patch({ shape: "polygon", placing: false })} className={chip(isPoly)}>
            <PolygonIcon size={11} /> Main levée
          </button>
        </div>
        <Input data-testid="zone-name-input" placeholder="Nom de la zone" value={draft.name}
          onChange={(e) => patch({ name: e.target.value })} className="h-8 text-xs" />
        {!isPoly && (
          <div className="flex items-center gap-2">
            <label className="text-[10px] mono text-muted-foreground w-14">Rayon m</label>
            <Input data-testid="zone-radius-input" type="number" value={draft.radius}
              onChange={(e) => patch({ radius: e.target.value })} className="h-8 text-xs" />
          </div>
        )}
        <div className="flex items-center gap-1.5">
          <span className="text-[10px] mono text-muted-foreground w-14">Alerte</span>
          {Object.entries(ALERTS).map(([a, label]) => (
            <button key={a} data-testid={`zone-alert-${a}`} onClick={() => patch({ alertOn: a })} className={chip(draft.alertOn === a)}>
              {label}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-1.5">
          {isPoly ? (
            <Button size="sm" variant={draft.drawing ? "default" : "secondary"} data-testid="zone-draw-btn"
              onClick={() => patch({ drawing: !draft.drawing })} className="h-7 text-[11px] flex-1">
              <PencilSimpleLine size={13} className="mr-1" /> {draft.drawing ? "Tracez sur la carte…" : draft.poly ? "Redessiner" : "Dessiner"}
            </Button>
          ) : (
            <Button size="sm" variant={draft.placing ? "default" : "secondary"} data-testid="zone-place-btn"
              onClick={() => patch({ placing: !draft.placing })} className="h-7 text-[11px] flex-1">
              <MapPinLine size={13} className="mr-1" /> {draft.placing ? "Cliquez la carte…" : draft.center ? "Recentrer" : "Placer le centre"}
            </Button>
          )}
          <Button size="sm" data-testid="zone-create-btn" onClick={onCreate}
            disabled={creating || !ready} className="h-7 text-[11px] flex-1">
            <Plus size={13} className="mr-1" /> Créer
          </Button>
        </div>
        {isPoly && draft.poly && (
          <div className="text-[10px] mono text-primary flex items-center gap-2" data-testid="zone-poly-info">
            Contour : {draft.poly.length} sommets
            <button data-testid="zone-poly-clear" onClick={() => patch({ poly: null })}
              className="ml-auto flex items-center gap-1 text-muted-foreground transition-colors hover:text-signal-alert">
              <Eraser size={12} /> Effacer
            </button>
          </div>
        )}
        {!isPoly && draft.center && (
          <div className="text-[10px] mono text-primary" data-testid="zone-center-info">
            Centre : {draft.center.lat.toFixed(5)}, {draft.center.lng.toFixed(5)}
          </div>
        )}
      </div>

      <div className="space-y-1" data-testid="trk-zone-list">
        {zones.length === 0 ? (
          <div className="text-[11px] text-muted-foreground text-center py-6">Aucune zone définie.</div>
        ) : zones.map((z) => (
          <div key={z.id} className="flex items-center gap-2 border border-border rounded-sm px-2 py-1.5" data-testid={`zone-item-${z.id}`}>
            <Path size={14} style={{ color: z.color || "#F59E0B" }} className="shrink-0" />
            <div className="min-w-0 flex-1">
              <div className="text-[12px] truncate">{z.name}</div>
              <div className="text-[9px] mono text-muted-foreground">
                {z.type === "circle" ? `cercle · ${Math.round(z.radius_m)} m` : `polygone · ${z.points?.length} pts`} · alerte {z.alert_on}
              </div>
            </div>
            <button data-testid={`zone-del-${z.id}`} onClick={() => onDelete(z.id)}
              className="text-muted-foreground hover:text-signal-alert shrink-0"><Trash size={13} /></button>
          </div>
        ))}
      </div>

      <div>
        <div className="text-[10px] uppercase tracking-widest mono text-muted-foreground mb-1">Événements de zone</div>
        <div className="space-y-1" data-testid="trk-zone-events">
          {events.length === 0 ? (
            <div className="text-[11px] text-muted-foreground text-center py-4">Aucun franchissement de zone.</div>
          ) : events.map((e, i) => (
            <div key={i} className="flex items-start gap-2 border rounded-sm px-2 py-1.5"
              style={{ borderColor: (SEV_COLOR[e.severity] || "#71717A") + "55", background: (SEV_COLOR[e.severity] || "#71717A") + "0d" }}>
              <Target size={13} style={{ color: SEV_COLOR[e.severity] || "#71717A" }} className="mt-0.5 shrink-0" />
              <div className="min-w-0 flex-1">
                <div className="text-[11px] text-foreground/90 leading-snug break-words">{e.message}</div>
                <div className="text-[9px] mono text-muted-foreground">{fmtT(e.ts)}</div>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
