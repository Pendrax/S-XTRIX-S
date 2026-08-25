import React, { useState, useEffect } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import {
  Sheet, SheetContent, SheetHeader, SheetTitle, SheetDescription,
} from "@/components/ui/sheet";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Slider } from "@/components/ui/slider";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Separator } from "@/components/ui/separator";
import { SlidersHorizontal, ArrowCounterClockwise, FloppyDisk } from "@phosphor-icons/react";
import { THREAT_META } from "@/lib/format";
import { toast } from "sonner";

const WEIGHT_LABELS = {
  no_encryption: "Chiffrement désactivé (A5/0)",
  strong_signal: "Signal anormalement fort",
  lac_anomaly: "LAC incohérent avec le voisinage",
  forced_reselection: "Réselection forcée (CRO élevé)",
  weak_neighbors: "Liste de voisinage courte",
  flapping: "Apparition/disparition suspecte",
  cell_barred: "Cellule barrée (RACH)",
  low_confidence: "Localisation peu fiable",
};
const WEIGHT_ORDER = ["no_encryption", "strong_signal", "lac_anomaly", "forced_reselection",
  "weak_neighbors", "flapping", "cell_barred", "low_confidence"];
const LEVEL_ORDER = ["critique", "eleve", "moyen", "faible"];

function WeightRow({ id, value, onChange }) {
  return (
    <div data-testid={`weight-row-${id}`}>
      <div className="flex justify-between items-center mb-1">
        <span className="text-[11px] text-foreground/80">{WEIGHT_LABELS[id]}</span>
        <span className="mono text-[11px] text-signal-active font-semibold w-8 text-right" data-testid={`weight-val-${id}`}>+{value}</span>
      </div>
      <Slider data-testid={`weight-slider-${id}`} value={[value]} min={0} max={60} step={1}
        onValueChange={(v) => onChange(id, v[0])} />
    </div>
  );
}

export function ThreatConfigPanel() {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const { data } = useQuery({ queryKey: ["threat-config"], queryFn: api.threatConfig });
  const [cfg, setCfg] = useState(null);

  useEffect(() => { if (data) setCfg(JSON.parse(JSON.stringify(data))); }, [data]);

  const invalidateAll = () => {
    ["threats", "campaign-correlation", "timeline", "threat-config"].forEach((k) =>
      qc.invalidateQueries({ queryKey: [k] }));
  };

  const saveM = useMutation({
    mutationFn: (body) => api.saveThreatConfig(body),
    onSuccess: (res) => { setCfg(JSON.parse(JSON.stringify(res))); invalidateAll(); toast.success("Réglages de détection enregistrés"); },
    onError: () => toast.error("Échec de l'enregistrement"),
  });
  const resetM = useMutation({
    mutationFn: () => api.resetThreatConfig(),
    onSuccess: (res) => { setCfg(JSON.parse(JSON.stringify(res))); invalidateAll(); toast.message("Réglages réinitialisés aux valeurs par défaut"); },
  });

  const setWeight = (id, v) => setCfg((c) => ({ ...c, weights: { ...c.weights, [id]: v } }));
  const setLevel = (id, v) => setCfg((c) => ({ ...c, levels: { ...c.levels, [id]: v } }));
  const setParam = (id, v) => setCfg((c) => ({ ...c, params: { ...c.params, [id]: v } }));

  return (
    <>
      <Button data-testid="open-threat-config" variant="outline" size="sm" onClick={() => setOpen(true)}
        className="h-7 rounded-sm text-[11px] gap-1.5 border-border bg-surface-elevated">
        <SlidersHorizontal size={13} /> Réglages
      </Button>
      <Sheet open={open} onOpenChange={setOpen}>
        <SheetContent side="right" className="w-[400px] sm:max-w-[400px] bg-surface border-border p-0 flex flex-col">
          <SheetHeader className="px-4 pt-4 pb-2 shrink-0">
          <SheetTitle className="flex items-center gap-2 text-sm"><SlidersHorizontal size={16} className="text-signal-active" /> Réglage de la détection Rogue BTS</SheetTitle>
          <SheetDescription className="text-[11px] leading-relaxed">
            Ajustez le poids de chaque indice et les seuils de menace selon votre terrain. Appliqué à toutes les analyses.
          </SheetDescription>
        </SheetHeader>

        {!cfg ? (
          <div className="p-6 text-xs text-muted-foreground">Chargement…</div>
        ) : (
          <ScrollArea className="flex-1 min-h-0">
            <div className="px-4 pb-4 space-y-5" data-testid="threat-config-form">
              {/* Weights */}
              <div>
                <div className="text-[10px] uppercase tracking-wider text-muted-foreground mb-2.5">Poids des indices (points)</div>
                <div className="space-y-3.5">
                  {WEIGHT_ORDER.map((id) => (
                    <WeightRow key={id} id={id} value={cfg.weights[id]} onChange={setWeight} />
                  ))}
                </div>
              </div>

              <Separator className="bg-border" />

              {/* Level thresholds */}
              <div>
                <div className="text-[10px] uppercase tracking-wider text-muted-foreground mb-2.5">Seuils de niveau (score min.)</div>
                <div className="space-y-3.5">
                  {LEVEL_ORDER.map((id) => (
                    <div key={id} data-testid={`level-row-${id}`}>
                      <div className="flex justify-between items-center mb-1">
                        <span className="text-[11px]" style={{ color: THREAT_META[id].color }}>{THREAT_META[id].label}</span>
                        <span className="mono text-[11px] w-8 text-right" style={{ color: THREAT_META[id].color }} data-testid={`level-val-${id}`}>≥{cfg.levels[id]}</span>
                      </div>
                      <Slider data-testid={`level-slider-${id}`} value={[cfg.levels[id]]} min={1} max={100} step={1}
                        onValueChange={(v) => setLevel(id, v[0])} />
                    </div>
                  ))}
                </div>
              </div>

              <Separator className="bg-border" />

              {/* Params */}
              <div>
                <div className="text-[10px] uppercase tracking-wider text-muted-foreground mb-2.5">Seuils de déclenchement</div>
                <div className="space-y-3.5">
                  <div data-testid="param-row-strong_signal_dbm">
                    <div className="flex justify-between items-center mb-1">
                      <span className="text-[11px] text-foreground/80">Seuil « signal fort »</span>
                      <span className="mono text-[11px] text-signal-active w-14 text-right">{cfg.params.strong_signal_dbm} dBm</span>
                    </div>
                    <Slider data-testid="param-slider-strong_signal_dbm" value={[cfg.params.strong_signal_dbm]} min={-120} max={-20} step={1}
                      onValueChange={(v) => setParam("strong_signal_dbm", v[0])} />
                  </div>
                  <div data-testid="param-row-cro_threshold">
                    <div className="flex justify-between items-center mb-1">
                      <span className="text-[11px] text-foreground/80">Seuil CRO (réselection)</span>
                      <span className="mono text-[11px] text-signal-active w-14 text-right">{cfg.params.cro_threshold} dB</span>
                    </div>
                    <Slider data-testid="param-slider-cro_threshold" value={[cfg.params.cro_threshold]} min={0} max={40} step={1}
                      onValueChange={(v) => setParam("cro_threshold", v[0])} />
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <div data-testid="param-row-mobile_spread_m">
                      <span className="text-[11px] text-foreground/80 block mb-1">IMSI-catcher mobile (m)</span>
                      <Input data-testid="param-input-mobile_spread_m" type="number" value={cfg.params.mobile_spread_m}
                        onChange={(e) => setParam("mobile_spread_m", parseInt(e.target.value || "0", 10))}
                        className="h-8 bg-surface-elevated border-border rounded-sm mono text-xs" />
                    </div>
                    <div data-testid="param-row-spatial_cluster_m">
                      <span className="text-[11px] text-foreground/80 block mb-1">Rayon cluster (m)</span>
                      <Input data-testid="param-input-spatial_cluster_m" type="number" value={cfg.params.spatial_cluster_m}
                        onChange={(e) => setParam("spatial_cluster_m", parseInt(e.target.value || "0", 10))}
                        className="h-8 bg-surface-elevated border-border rounded-sm mono text-xs" />
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </ScrollArea>
        )}

        <div className="shrink-0 border-t border-border p-3 flex items-center gap-2">
          <Button data-testid="reset-threat-config" variant="ghost" size="sm" onClick={() => resetM.mutate()}
            disabled={resetM.isPending} className="h-8 rounded-sm text-[11px] gap-1.5 text-muted-foreground">
            <ArrowCounterClockwise size={13} /> Réinitialiser
          </Button>
          <Button data-testid="save-threat-config" size="sm" onClick={() => saveM.mutate(cfg)}
            disabled={!cfg || saveM.isPending} className="ml-auto h-8 rounded-sm text-[11px] gap-1.5">
            <FloppyDisk size={13} /> Enregistrer
          </Button>
        </div>
      </SheetContent>
    </Sheet>
    </>
  );
}
