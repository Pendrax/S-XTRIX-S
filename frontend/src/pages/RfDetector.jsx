import React, { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "@/lib/api";
import { useSession } from "@/context/SessionContext";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { WaveSine, Play, Stop, MagnifyingGlass, Database, WarningCircle, Broadcast, Scan } from "@phosphor-icons/react";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { toast } from "sonner";

const fmtFreq = (hz) => (hz ? `${(hz / 1e6).toFixed(3)} MHz` : "—");

const BAND_PRESETS = {
  ism315: { lo: 313.0, hi: 317.0, label: "315 MHz ISM" },
  ism433: { lo: 433.0, hi: 434.8, label: "433 MHz ISM" },
  ism868: { lo: 868.0, hi: 870.0, label: "868 MHz SRD (EU)" },
  ism915: { lo: 902.0, hi: 928.0, label: "915 MHz ISM (US)" },
  subghz: { lo: 300.0, hi: 928.0, label: "Sub-GHz complet" },
};

function SignalCard({ s, onCascade, cascading, onRtl433, rtl433, decoding }) {
  const m = s.match || {};
  const gsm = s.gsm;
  const subghz = !!m.band; // 315/433/868/915 ISM
  return (
    <div className="border border-border rounded-sm p-2.5 bg-surface" data-testid={`rf-signal-${s.freq_mhz}`}>
      <div className="flex items-center gap-3 flex-wrap">
        <span className="mono text-sm font-bold text-signal-active">{s.freq_mhz} MHz</span>
        <span className="mono text-[10px] text-muted-foreground">{s.peak_dbm} dBm · SNR {s.snr_db} dB · BW {s.bandwidth_khz} kHz</span>
        {m.band && <span className="mono text-[10px] px-1.5 py-0.5 rounded-sm border border-primary/40 text-primary">{m.band}</span>}
        {gsm && (
          <span className="mono text-[10px] px-1.5 py-0.5 rounded-sm border border-signal-warning/50 text-signal-warning bg-signal-warning/10">
            GSM · ARFCN {gsm.arfcn} · {gsm.band}
          </span>
        )}
        <div className="ml-auto flex items-center gap-1.5">
          {subghz && (
            <button data-testid="btn-launch-rtl433" onClick={() => onRtl433(s.freq_mhz)} disabled={decoding}
              className="bg-signal-active/15 hover:bg-signal-active/25 text-signal-active border border-signal-active/30 h-6 px-2 rounded-sm text-[10px] font-medium mono uppercase transition-colors flex items-center gap-1 disabled:opacity-50">
              <Scan size={12} /> {decoding ? "…" : "Décoder (rtl_433)"}
            </button>
          )}
          {gsm && (
            <Button data-testid={`rf-cascade-${gsm.arfcn}`} size="sm" onClick={() => onCascade(gsm.arfcn)} disabled={cascading}
              className="h-6 gap-1 rounded-sm text-[10px] px-2">
              <Broadcast size={12} /> Écouter (livemon ARFCN {gsm.arfcn})
            </Button>
          )}
        </div>
      </div>
      {(m.exact_count > 0 || m.band_count > 0) && (
        <div className="mt-1.5 space-y-1">
          {m.exact?.length > 0 && (
            <div className="text-[10px]">
              <span className="text-signal-alert font-semibold">Correspondance exacte ({m.exact_count}) : </span>
              <span className="text-foreground">{m.exact.map((d) => `${d.manufacturer || ""} ${d.name}`.trim()).slice(0, 4).join(" · ")}</span>
            </div>
          )}
          {m.band_count > 0 && (
            <div className="text-[10px] text-muted-foreground">
              Autres dans la bande ({m.band_count}) : {m.band_matches?.slice(0, 4).map((d) => d.name).join(" · ")}
            </div>
          )}
        </div>
      )}
      {rtl433 && (
        <div className="mt-2 border-t border-border/50 pt-2" data-testid={`rtl433-result-${s.freq_mhz}`}>
          <div className="text-[10px] uppercase tracking-wider text-signal-active mb-1">rtl_433 · {rtl433.count} trame(s) décodée(s)</div>
          {rtl433.count === 0 ? (
            <div className="text-[10px] text-muted-foreground mono">Aucun appareil décodé sur cette fréquence pendant l'écoute.</div>
          ) : (
            <div className="space-y-1">
              {rtl433.events.slice(0, 8).map((ev, i) => (
                <div key={i} className="text-[10px] mono text-foreground bg-background border border-border/50 rounded-sm px-2 py-1 overflow-x-auto">
                  <span className="text-signal-active">{ev.model || "?"}</span>
                  {ev.id != null && <span className="text-muted-foreground"> · id {ev.id}</span>}
                  {ev.channel != null && <span className="text-muted-foreground"> · ch {ev.channel}</span>}
                  {ev.temperature_C != null && <span> · {ev.temperature_C}°C</span>}
                  {ev.humidity != null && <span> · {ev.humidity}%</span>}
                  {ev.battery_ok != null && <span> · bat {ev.battery_ok ? "ok" : "low"}</span>}
                  {ev.button != null && <span> · btn {ev.button}</span>}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export default function RfDetector() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { activeId } = useSession();
  const [tab, setTab] = useState("sweep");
  const [band, setBand] = useState("ism433");
  const [device, setDevice] = useState("rtl-sdr");
  const [gain, setGain] = useState("");
  // DB browser filters
  const [q, setQ] = useState("");
  const [cat, setCat] = useState("all");
  const [ismBand, setIsmBand] = useState("all");

  const { data: st } = useQuery({ queryKey: ["rf-sweep"], queryFn: api.rfSweepStatus, refetchInterval: 2000 });
  const { data: stats } = useQuery({ queryKey: ["rf-stats"], queryFn: api.rfStats });
  const { data: protos } = useQuery({
    queryKey: ["rf-protocols", q, cat, ismBand],
    queryFn: () => api.rfProtocols({ q, category: cat === "all" ? "" : cat, band: ismBand === "all" ? "" : ismBand, limit: 300 }),
  });

  const startM = useMutation({
    mutationFn: () => api.rfSweepStart({ band, device, gain: gain.trim() || undefined }),
    onSuccess: () => { toast.success("Balayage RF démarré"); qc.invalidateQueries({ queryKey: ["rf-sweep"] }); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Démarrage impossible"),
  });
  const stopM = useMutation({ mutationFn: api.rfSweepStop, onSuccess: () => { toast.info("Balayage arrêté"); qc.invalidateQueries({ queryKey: ["rf-sweep"] }); } });

  const cascadeM = useMutation({
    mutationFn: async (arfcn) => {
      await api.rfSweepStop();
      if (!activeId) { const e = new Error("no-session"); e.code = "no-session"; throw e; }
      return api.livemonStart(activeId, { arfcn });
    },
    onSuccess: () => { toast.success("grgsm_livemon lancé sur le canal — redirection vers Capture"); navigate("/capture"); },
    onError: (e) => {
      if (e?.code === "no-session") { toast.error("Créez ou sélectionnez une session d'abord (bouton Nouvelle session)"); navigate("/capture"); }
      else toast.error(e?.response?.data?.detail || "Impossible de lancer livemon");
    },
  });

  const [rtl433Results, setRtl433Results] = useState({});
  const rtl433M = useMutation({
    mutationFn: (freq_mhz) => api.rfRtl433({ freq_mhz, duration_s: 8 }),
    onSuccess: (r) => { setRtl433Results((p) => ({ ...p, [r.freq_mhz]: r })); r.count ? toast.success(`rtl_433 : ${r.count} trame(s) décodée(s)`) : toast.info("rtl_433 : aucun appareil décodé"); },
    onError: (e) => toast.error(e?.response?.data?.detail || "rtl_433 indisponible"),
  });

  const running = !!st?.running;
  const installed = !!st?.installed;
  const backends = st?.backends?.backends || [];
  const curBackend = backends.find((b) => b.id === device);
  const deviceAvail = curBackend ? curBackend.available : installed;
  const seen = st?.seen || [];
  const live = st?.signals || [];
  const bands = st?.bands || {};
  const bandOptions = Object.keys(bands).length ? bands : BAND_PRESETS;
  const categories = stats?.categories ? Object.entries(stats.categories).sort((a, b) => b[1] - a[1]) : [];
  const ismLabels = ["300–350 MHz", "390 MHz", "433 MHz ISM", "780 MHz", "868 MHz SRD", "915 MHz ISM"];
  const devices = protos?.devices || [];

  return (
    <div className="flex flex-col h-full min-h-0" data-testid="rf-page">
      <div className="px-4 py-2.5 border-b border-border flex items-center gap-3 flex-wrap">
        <WaveSine size={16} className="text-primary" />
        <span className="text-sm font-semibold">Détecteur RF — toute fréquence</span>
        <span className="text-[10px] mono text-muted-foreground" data-testid="rf-db-count">
          base : {stats?.total || 0} protocoles · v{stats?.version || "?"}
        </span>
        <div className="ml-auto flex gap-2">
          {[["sweep", "Balayage RF"], ["db", "Base de protocoles"]].map(([k, label]) => (
            <button key={k} data-testid={`rf-tab-${k}`} onClick={() => setTab(k)}
              className={`h-7 px-3 rounded-sm text-[11px] border transition-colors ${k === tab
                ? "border-primary bg-primary/15 text-primary" : "border-border text-muted-foreground hover:bg-white/5"}`}>
              {label}
            </button>
          ))}
        </div>
      </div>

      {tab === "sweep" ? (
        <div className="flex-1 flex flex-col min-h-0" data-testid="rf-sweep">
          <div className="p-4 space-y-3 border-b border-border">
            <p className="text-[11px] text-muted-foreground leading-snug">
              Balaye une bande <span className="font-semibold">ISM Sub-GHz</span> via <span className="mono">rtl_power</span>, détecte les porteuses au-dessus du plancher de bruit
              et identifie chaque fréquence active à partir de la base <a href="https://github.com/Ringmast4r/RF-Protocol-Database" target="_blank" rel="noreferrer" className="text-primary underline">RF-Protocol-Database</a> (692 signatures).
              Nécessite la clé RTL-SDR (local).
            </p>
            {st && !deviceAvail && (
              <div className="text-[10px] mono text-signal-alert flex items-center gap-1" data-testid="rf-unavailable">
                <WarningCircle size={12} /> {curBackend?.tool || "rtl_power"} introuvable — {curBackend?.label || "RTL-SDR"} requis (local · ./install-wideband.sh)
              </div>
            )}
            <div className="flex items-end gap-3 flex-wrap">
              <div className="w-44">
                <label className="text-[9px] uppercase tracking-wider text-muted-foreground">SDR</label>
                <Select value={device} onValueChange={setDevice} disabled={running}>
                  <SelectTrigger data-testid="rf-device" className="h-9 mt-0.5 rounded-sm text-xs mono bg-surface border-border"><SelectValue /></SelectTrigger>
                  <SelectContent className="bg-surface-elevated border-border">
                    {(backends.length ? backends : [{ id: "rtl-sdr", label: "RTL-SDR", available: installed }]).map((b) => (
                      <SelectItem key={b.id} value={b.id} className="text-xs mono">{b.label}{b.available ? "" : " · indispo"}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="w-56">
                <label className="text-[9px] uppercase tracking-wider text-muted-foreground">Bande</label>
                <Select value={band} onValueChange={setBand} disabled={running}>
                  <SelectTrigger data-testid="rf-band" className="h-9 mt-0.5 rounded-sm text-xs mono bg-surface border-border"><SelectValue /></SelectTrigger>
                  <SelectContent className="bg-surface-elevated border-border">
                    {Object.entries(bandOptions).map(([k, v]) => (
                      <SelectItem key={k} value={k} className="text-xs mono">{v.label} ({v.lo}–{v.hi} MHz)</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="w-20">
                <label className="text-[9px] uppercase tracking-wider text-muted-foreground">Gain</label>
                <Input value={gain} disabled={running} onChange={(e) => setGain(e.target.value)} placeholder="auto"
                  className="h-9 rounded-sm text-sm mono mt-0.5" data-testid="rf-gain" />
              </div>
              {running ? (
                <Button data-testid="rf-stop-btn" variant="outline" onClick={() => stopM.mutate()}
                  className="h-9 gap-1.5 rounded-sm border-signal-alert text-signal-alert"><Stop size={15} /> Arrêter</Button>
              ) : (
                <Button data-testid="rf-start-btn" onClick={() => startM.mutate()} disabled={startM.isPending || !deviceAvail}
                  className="h-9 gap-1.5 rounded-sm"><Play size={15} weight="fill" /> Lancer le balayage</Button>
              )}
              {running && (
                <span className="mono text-[10px] text-muted-foreground" data-testid="rf-sweep-info">
                  {st.sweeps} balayage(s) · plancher {st.noise_floor_dbm ?? "?"} dBm · {live.length} signal(aux)
                </span>
              )}
            </div>
            {st?.error && <div className="text-[11px] text-signal-alert" data-testid="rf-error">{st.error}</div>}
          </div>
          <ScrollArea className="flex-1">
            <div className="p-4 space-y-2 max-w-4xl" data-testid="rf-signals">
              {seen.length === 0 ? (
                <div className="text-center py-14 text-muted-foreground" data-testid="rf-signals-empty">
                  <WaveSine size={30} className="mx-auto mb-3 opacity-40" />
                  <p className="text-sm">Aucun signal détecté</p>
                  <p className="text-[11px] mt-1">Lancez un balayage sur une bande ISM (RTL-SDR requis).</p>
                </div>
              ) : (
                <>
                  <div className="text-[10px] uppercase tracking-wider text-muted-foreground">Fréquences actives détectées ({seen.length})</div>
                  {seen.map((s) => <SignalCard key={s.freq_mhz} s={s} onCascade={cascadeM.mutate} cascading={cascadeM.isPending}
                    onRtl433={rtl433M.mutate} rtl433={rtl433Results[s.freq_mhz]} decoding={rtl433M.isPending && rtl433M.variables === s.freq_mhz} />)}
                </>
              )}
            </div>
          </ScrollArea>
        </div>
      ) : (
        <div className="flex-1 flex flex-col min-h-0" data-testid="rf-db">
          <div className="p-4 border-b border-border flex items-end gap-3 flex-wrap">
            <div className="relative flex-1 min-w-[220px]">
              <label className="text-[9px] uppercase tracking-wider text-muted-foreground">Recherche</label>
              <MagnifyingGlass size={13} className="absolute left-2 top-[26px] text-muted-foreground" />
              <Input data-testid="rf-search" value={q} onChange={(e) => setQ(e.target.value)}
                placeholder="nom, fabricant…" className="h-9 pl-7 rounded-sm text-sm mt-0.5" />
            </div>
            <div className="w-56">
              <label className="text-[9px] uppercase tracking-wider text-muted-foreground">Catégorie</label>
              <Select value={cat} onValueChange={setCat}>
                <SelectTrigger data-testid="rf-category" className="h-9 mt-0.5 rounded-sm text-xs bg-surface border-border"><SelectValue /></SelectTrigger>
                <SelectContent className="bg-surface-elevated border-border max-h-72">
                  <SelectItem value="all" className="text-xs">Toutes catégories</SelectItem>
                  {categories.map(([c, n]) => <SelectItem key={c} value={c} className="text-xs">{c} ({n})</SelectItem>)}
                </SelectContent>
              </Select>
            </div>
            <div className="w-44">
              <label className="text-[9px] uppercase tracking-wider text-muted-foreground">Bande ISM</label>
              <Select value={ismBand} onValueChange={setIsmBand}>
                <SelectTrigger data-testid="rf-ism-band" className="h-9 mt-0.5 rounded-sm text-xs bg-surface border-border"><SelectValue /></SelectTrigger>
                <SelectContent className="bg-surface-elevated border-border">
                  <SelectItem value="all" className="text-xs">Toutes bandes</SelectItem>
                  {ismLabels.map((b) => <SelectItem key={b} value={b} className="text-xs">{b}</SelectItem>)}
                </SelectContent>
              </Select>
            </div>
          </div>
          <ScrollArea className="flex-1">
            <div className="min-w-[820px]">
              <div className="grid grid-cols-[1.8fr_1fr_1.4fr_0.9fr_0.9fr] gap-2 px-4 py-1.5 text-[9px] uppercase tracking-wider text-muted-foreground border-b border-border sticky top-0 bg-surface z-10">
                <span>Appareil</span><span>Fabricant</span><span>Catégorie</span><span>Modulation</span><span>Fréquence</span>
              </div>
              {devices.length === 0 ? (
                <div className="text-center py-16 text-muted-foreground" data-testid="rf-db-empty">
                  <Database size={30} className="mx-auto mb-3 opacity-40" />Aucun protocole trouvé
                </div>
              ) : (
                devices.map((d, idx) => (
                  <div key={`${d.device_id || "x"}-${idx}`} data-testid={`rf-proto-${d.device_id || idx}`}
                    className="grid grid-cols-[1.8fr_1fr_1.4fr_0.9fr_0.9fr] gap-2 px-4 py-1.5 text-[11px] border-b border-border/40 hover:bg-white/5 items-center">
                    <span className="text-foreground">{d.name}</span>
                    <span className="text-muted-foreground truncate">{d.manufacturer || "—"}</span>
                    <span className="text-muted-foreground truncate">{d.category || "—"}</span>
                    <span className="mono text-[10px] text-primary truncate">{d.modulation || "—"}</span>
                    <span className="mono text-[10px]">{fmtFreq(d.frequency)}</span>
                  </div>
                ))
              )}
              <div className="px-4 py-2 text-[10px] text-muted-foreground" data-testid="rf-db-footer">
                {protos?.count || 0} affiché(s) sur {protos?.total || 0} protocoles
              </div>
            </div>
          </ScrollArea>
        </div>
      )}
    </div>
  );
}
