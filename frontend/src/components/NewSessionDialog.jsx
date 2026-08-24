import React, { useState } from "react";
import { useMutation, useQueryClient, useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useSession } from "@/context/SessionContext";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger, DialogFooter, DialogDescription } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Checkbox } from "@/components/ui/checkbox";
import { toast } from "sonner";
import { Plus, Cpu, Broadcast } from "@phosphor-icons/react";

const BANDS = ["GSM900", "DCS1800"];

export function NewSessionDialog({ trigger }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [notes, setNotes] = useState("");
  const [bands, setBands] = useState(["GSM900"]);
  const [mode, setMode] = useState("simulator");
  const [gain, setGain] = useState("auto");
  const [lat, setLat] = useState("48.8566");
  const [lon, setLon] = useState("2.3522");
  const [pointName, setPointName] = useState("Point de mesure 1");
  const { setActiveId, refetchSessions } = useSession();
  const qc = useQueryClient();

  const { data: hw } = useQuery({ queryKey: ["hardware"], queryFn: api.hardware });
  const hwReady = !!hw?.can_use_hardware;

  const mutation = useMutation({
    mutationFn: (payload) => api.createSession(payload),
    onSuccess: (s) => {
      toast.success(`Session « ${s.name} » créée`);
      setActiveId(s.id);
      qc.invalidateQueries({ queryKey: ["sessions"] });
      refetchSessions();
      setOpen(false);
      setName("");
    },
    onError: () => toast.error("Échec de création de la session"),
  });

  const toggleBand = (b) =>
    setBands((prev) => (prev.includes(b) ? prev.filter((x) => x !== b) : [...prev, b]));

  const submit = () => {
    if (!name.trim()) return toast.error("Nom de session requis");
    mutation.mutate({
      name: name.trim(),
      notes,
      bands: bands.length ? bands : ["GSM900"],
      mode,
      gain: mode === "hardware" ? gain : "auto",
      hardware: mode === "hardware" ? "RTL-SDR (gr-gsm)" : "RTL-SDR (mock)",
      measurement_point:
        lat && lon ? { name: pointName, lat: parseFloat(lat), lon: parseFloat(lon), source: "manual" } : null,
    });
  };

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        {trigger || (
          <Button data-testid="new-session-btn" size="sm" className="gap-1.5 rounded-sm">
            <Plus size={16} weight="bold" /> Nouvelle session
          </Button>
        )}
      </DialogTrigger>
      <DialogContent className="bg-surface border-border sm:max-w-md" data-testid="new-session-dialog">
        <DialogHeader>
          <DialogTitle className="font-sans">Nouvelle session de scan</DialogTitle>
          <DialogDescription className="text-xs text-muted-foreground">Configurez le matériel, les bandes et le point de mesure.</DialogDescription>
        </DialogHeader>
        <div className="space-y-4 py-2">
          <div className="space-y-1.5">
            <Label className="text-xs text-muted-foreground">Nom</Label>
            <Input data-testid="session-name-input" value={name} onChange={(e) => setName(e.target.value)}
              placeholder="Ex: Campagne quartier nord" className="bg-surface-elevated border-border rounded-sm" />
          </div>
          <div className="space-y-1.5">
            <Label className="text-xs text-muted-foreground">Bandes</Label>
            <div className="flex gap-4">
              {BANDS.map((b) => (
                <label key={b} className="flex items-center gap-2 text-sm cursor-pointer mono">
                  <Checkbox checked={bands.includes(b)} onCheckedChange={() => toggleBand(b)}
                    data-testid={`band-${b}`} />
                  {b}
                </label>
              ))}
            </div>
          </div>
          <div className="space-y-1.5">
            <Label className="text-xs text-muted-foreground">Mode d'acquisition</Label>
            <div className="grid grid-cols-2 gap-2">
              <button type="button" data-testid="mode-simulator" onClick={() => setMode("simulator")}
                className={`flex items-start gap-2 px-2.5 py-2 rounded-sm border text-left transition-colors ${mode === "simulator" ? "border-primary bg-primary/10" : "border-border bg-surface-elevated hover:bg-white/5"}`}>
                <Broadcast size={16} className={mode === "simulator" ? "text-primary mt-0.5" : "text-muted-foreground mt-0.5"} />
                <div>
                  <div className="text-xs font-medium">Simulateur</div>
                  <div className="text-[10px] text-muted-foreground">Données générées</div>
                </div>
              </button>
              <button type="button" data-testid="mode-hardware" disabled={!hwReady}
                onClick={() => hwReady && setMode("hardware")}
                className={`flex items-start gap-2 px-2.5 py-2 rounded-sm border text-left transition-colors disabled:opacity-40 disabled:cursor-not-allowed ${mode === "hardware" ? "border-signal-trusted bg-signal-trusted/10" : "border-border bg-surface-elevated hover:bg-white/5"}`}>
                <Cpu size={16} className={mode === "hardware" ? "text-signal-trusted mt-0.5" : "text-muted-foreground mt-0.5"} />
                <div>
                  <div className="text-xs font-medium">RTL-SDR réel</div>
                  <div className="text-[10px]" style={{ color: hwReady ? "#10B981" : "#EF4444" }}>
                    {hwReady ? "Matériel détecté" : (hw?.hardware_note || "Matériel absent")}
                  </div>
                </div>
              </button>
            </div>
            {mode === "hardware" && (
              <p className="text-[10px] text-muted-foreground leading-relaxed pt-0.5">
                Scan continu réel via gr-gsm (<span className="mono">grgsm_scanner</span>). Pipeline identique (cellules, événements, PCAP, carte).
              </p>
            )}
          </div>

          {mode === "hardware" && (
            <div className="space-y-1.5">
              <Label className="text-xs text-muted-foreground">Gain RF (dB, ou « auto »)</Label>
              <Input data-testid="gain-input" value={gain} onChange={(e) => setGain(e.target.value)}
                placeholder="auto" className="bg-surface-elevated border-border rounded-sm mono h-8" />
            </div>
          )}

          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label className="text-xs text-muted-foreground">Latitude</Label>
              <Input data-testid="point-lat-input" value={lat} onChange={(e) => setLat(e.target.value)}
                className="bg-surface-elevated border-border rounded-sm mono" />
            </div>
            <div className="space-y-1.5">
              <Label className="text-xs text-muted-foreground">Longitude</Label>
              <Input data-testid="point-lon-input" value={lon} onChange={(e) => setLon(e.target.value)}
                className="bg-surface-elevated border-border rounded-sm mono" />
            </div>
          </div>
          <div className="space-y-1.5">
            <Label className="text-xs text-muted-foreground">Notes</Label>
            <Textarea data-testid="session-notes-input" value={notes} onChange={(e) => setNotes(e.target.value)}
              placeholder="Contexte, matériel, autorisation…" className="bg-surface-elevated border-border rounded-sm h-20" />
          </div>
        </div>
        <DialogFooter>
          <Button data-testid="create-session-submit" onClick={submit} disabled={mutation.isPending}
            className="rounded-sm w-full">
            {mutation.isPending ? "Création…" : "Créer la session"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
