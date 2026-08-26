import React, { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { IdentificationCard, Key, Play, Stop, ArrowsClockwise, Target, WarningCircle, CheckCircle, Broadcast, BellRinging, X, Crosshair, MapPin } from "@phosphor-icons/react";
import { Link } from "react-router-dom";
import { toast } from "sonner";

function Stat({ label, value, tone }) {
  return (
    <div className="border border-border rounded-sm px-3 py-2 bg-background">
      <div className="text-[9px] uppercase tracking-wider text-muted-foreground">{label}</div>
      <div className={`mono text-lg font-bold ${tone || "text-foreground"}`}>{value}</div>
    </div>
  );
}

function DecoderCard() {
  const [pseudonym, setPseudonym] = useState("");
  const [key, setKey] = useState("");
  const [fmt, setFmt] = useState("ascii");
  const [res, setRes] = useState(null);
  const m = useMutation({
    mutationFn: () => api.tmsiDecode({ pseudonym, key, key_format: fmt }),
    onSuccess: (r) => { setRes(r); r.valid ? toast.success(`IMSI : ${r.imsi}`) : toast.warning("Déchiffré, mais l'IMSI semble invalide (clé incorrecte ?)"); },
    onError: (e) => { setRes(null); toast.error(e?.response?.data?.detail || "Décodage impossible"); },
  });
  return (
    <div className="border border-border rounded-sm bg-surface p-4 space-y-3" data-testid="tmsi-decoder">
      <div className="flex items-center gap-2"><Key size={15} className="text-primary" weight="duotone" />
        <span className="text-sm font-semibold">Décodeur TMSI EAP-SIM/AKA</span>
        <span className="text-[10px] mono text-muted-foreground ml-auto">3GPP S3-020654</span></div>
      <p className="text-[11px] text-muted-foreground leading-snug">Déchiffre un pseudonyme d'identité temporaire (EAP-SIM/AKA) en IMSI permanent à l'aide de la clé AES-128 du serveur 3GPP-AAA. Calcul pur — fonctionne sans matériel.</p>
      <div>
        <label className="text-[9px] uppercase tracking-wider text-muted-foreground">Pseudonyme (identité temporaire)</label>
        <Input data-testid="tmsi-pseudonym" value={pseudonym} onChange={(e) => setPseudonym(e.target.value)} placeholder="ex : AAeCXvecP0xrn2gro3/WAFU (ou user@realm)" className="h-9 rounded-sm text-xs mono mt-0.5" />
      </div>
      <div className="flex items-end gap-2 flex-wrap">
        <div className="flex-1 min-w-[180px]"><label className="text-[9px] uppercase tracking-wider text-muted-foreground">Clé AES du serveur AAA</label>
          <Input data-testid="tmsi-key" value={key} onChange={(e) => setKey(e.target.value)} placeholder="16 car. ASCII ou 32 hex" className="h-9 rounded-sm text-xs mono mt-0.5" /></div>
        <div className="w-24"><label className="text-[9px] uppercase tracking-wider text-muted-foreground">Format</label>
          <Select value={fmt} onValueChange={setFmt}><SelectTrigger data-testid="tmsi-key-format" className="h-9 mt-0.5 rounded-sm text-xs bg-surface border-border"><SelectValue /></SelectTrigger>
            <SelectContent className="bg-surface-elevated border-border"><SelectItem value="ascii" className="text-xs">ASCII</SelectItem><SelectItem value="hex" className="text-xs">Hex</SelectItem></SelectContent></Select></div>
        <Button data-testid="tmsi-decode-btn" onClick={() => m.mutate()} disabled={m.isPending || !pseudonym || !key} className="h-9 gap-1.5 rounded-sm"><Key size={14} /> Décoder</Button>
      </div>
      {res && (
        <div data-testid="tmsi-decode-result" className={`rounded-sm p-3 border ${res.valid ? "border-signal-active/40 bg-signal-active/5" : "border-signal-warning/40 bg-signal-warning/5"}`}>
          <div className="flex items-center gap-2 text-[11px]">{res.valid ? <CheckCircle size={14} className="text-signal-active" /> : <WarningCircle size={14} className="text-signal-warning" />}
            <span className="uppercase tracking-wider text-[9px] text-muted-foreground">IMSI déchiffré</span></div>
          <div className="mono text-xl font-bold text-foreground mt-1">{res.imsi || "—"}</div>
          <div className="mono text-[10px] text-muted-foreground mt-1 break-all">tag {res.tag} · key-ind {res.key_indicator} · {res.imsi_digits} chiffres · brut {res.raw_hex}</div>
        </div>
      )}
    </div>
  );
}

function MapperCard() {
  const qc = useQueryClient();
  const [note, setNote] = useState("");
  const [obs, setObs] = useState("");
  const { data: st } = useQuery({ queryKey: ["tmsi-map"], queryFn: api.tmsiMapStatus, refetchInterval: 2500 });
  const { data: live } = useQuery({ queryKey: ["tmsi-live"], queryFn: () => api.tmsiMapLive(120), refetchInterval: 2500 });
  const inv = () => { qc.invalidateQueries({ queryKey: ["tmsi-map"] }); qc.invalidateQueries({ queryKey: ["tmsi-live"] }); };

  const startM = useMutation({ mutationFn: () => api.tmsiMapStart(note), onSuccess: () => { inv(); toast.info("Tour démarré — paginez la cible (appel / SMS silencieux)"); }, onError: (e) => toast.error(e?.response?.data?.detail || "Erreur") });
  const stopM = useMutation({ mutationFn: api.tmsiMapStop, onSuccess: (r) => { inv(); toast.success(`Tour enregistré (${r.rounds.at(-1)?.count || 0} TMSI)`); }, onError: (e) => toast.error(e?.response?.data?.detail || "Erreur") });
  const resetM = useMutation({ mutationFn: api.tmsiMapReset, onSuccess: inv });
  const obsM = useMutation({ mutationFn: (val) => api.tmsiMapObserve(val ?? obs.split(/[\s,]+/).filter(Boolean)), onSuccess: () => { setObs(""); inv(); }, onError: (e) => toast.error(e?.response?.data?.detail || "Erreur") });
  const targetM = useMutation({ mutationFn: (tmsi) => api.tmsiMapSetTarget(tmsi), onSuccess: (r) => { inv(); toast.success(`Cible verrouillée : ${r.target} — surveillance active`); }, onError: (e) => toast.error(e?.response?.data?.detail || "Erreur") });
  const clearTargetM = useMutation({ mutationFn: api.tmsiMapClearTarget, onSuccess: inv });
  const configM = useMutation({ mutationFn: (v) => api.tmsiMapConfig({ auto_goniometry: v }), onSuccess: (r) => { inv(); toast.info(`Auto-goniométrie ${r.auto_goniometry ? "armée" : "désactivée"}`); } });

  const recording = !!st?.recording;
  const feed = live?.items || [];

  return (
    <div className="border border-border rounded-sm bg-surface p-4 space-y-3" data-testid="tmsi-mapper">
      <div className="flex items-center gap-2"><Target size={15} className="text-primary" weight="duotone" />
        <span className="text-sm font-semibold">Mappeur MSISDN → TMSI</span>
        <span className="text-[10px] mono text-muted-foreground ml-auto">intersection paging</span></div>
      <p className="text-[11px] text-muted-foreground leading-snug">À chaque tour, paginez la cible (appel / SMS silencieux) : le mappeur capture automatiquement les TMSI paginées depuis le <b>flux de capture live</b>. La TMSI présente dans <b>tous</b> les tours est celle de la cible. Verrouillez-la pour être alerté dès qu'elle est re-paginée.</p>

      {/* target watch */}
      {st?.target && (
        <div className={`rounded-sm p-2.5 border ${st.target_alert_count ? "border-signal-alert bg-signal-alert/10 animate-pulse" : "border-signal-warning/40 bg-signal-warning/5"}`} data-testid="tmsi-target-box">
          <div className="flex items-center gap-2">
            <BellRinging size={14} className={st.target_alert_count ? "text-signal-alert" : "text-signal-warning"} weight="fill" />
            <span className="text-[10px] uppercase tracking-wider text-muted-foreground">Cible surveillée</span>
            <span className="mono text-sm font-bold text-foreground">{st.target}</span>
            {st.target_context?.operator && <span className="mono text-[10px] text-primary">{st.target_context.operator}</span>}
            {st.target_context?.lac != null && <span className="mono text-[10px] text-muted-foreground">LAC {st.target_context.lac}/CI {st.target_context.cid}</span>}
            <button data-testid="tmsi-target-clear" onClick={() => clearTargetM.mutate()} className="ml-auto text-muted-foreground hover:text-signal-alert"><X size={14} /></button>
          </div>
          {st.target_alert_count > 0 && (
            <div className="mt-1.5 space-y-0.5" data-testid="tmsi-target-alerts">
              <div className="text-[10px] uppercase tracking-wider text-signal-alert">{st.target_alert_count} re-pagination(s) détectée(s){st.auto_goniometry ? " · goniométrie auto" : ""}</div>
              {st.target_alerts.slice(0, 4).map((a, i) => (
                <div key={`${a.ts}-${i}`} className="mono text-[10px] text-foreground flex items-center gap-1 flex-wrap">
                  <span>↺ {new Date(a.ts * 1000).toLocaleTimeString()}{a.operator ? ` · ${a.operator}` : ""}{a.lac != null ? ` · LAC ${a.lac}/CI ${a.cid}` : ""}</span>
                  {a.goniometry ? (
                    <Link to="/kraken" data-testid={`tmsi-gonio-fix-${i}`} className="text-signal-active flex items-center gap-0.5 hover:underline"><MapPin size={10} weight="fill" />{a.goniometry.lat.toFixed(5)},{a.goniometry.lon.toFixed(5)} (±{a.goniometry.error_m}m)</Link>
                  ) : a.gonio_msg ? (
                    <span className="text-signal-warning" data-testid={`tmsi-gonio-msg-${i}`}>{a.gonio_msg.length > 66 ? a.gonio_msg.slice(0, 66) + "…" : a.gonio_msg}</span>
                  ) : null}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      <div className="flex items-end gap-2 flex-wrap">
        {recording ? (
          <Button data-testid="tmsi-round-stop" onClick={() => stopM.mutate()} className="h-9 gap-1.5 rounded-sm border-signal-alert text-signal-alert" variant="outline"><Stop size={14} /> Arrêter le tour #{st?.active?.id}</Button>
        ) : (
          <><div className="w-40"><label className="text-[9px] uppercase tracking-wider text-muted-foreground">Note (option)</label>
            <Input data-testid="tmsi-round-note" value={note} onChange={(e) => setNote(e.target.value)} placeholder="tour 1" className="h-9 rounded-sm text-xs mt-0.5" /></div>
          <Button data-testid="tmsi-round-start" onClick={() => startM.mutate()} className="h-9 gap-1.5 rounded-sm"><Play size={14} weight="fill" /> Démarrer un tour</Button></>
        )}
        <button data-testid="tmsi-autogonio" onClick={() => configM.mutate(!st?.auto_goniometry)}
          className={`h-9 px-2.5 rounded-sm border text-[11px] mono flex items-center gap-1.5 transition-colors ${st?.auto_goniometry ? "border-signal-alert bg-signal-alert/10 text-signal-alert" : "border-border text-muted-foreground hover:bg-white/5"}`}>
          <Crosshair size={13} /> Auto-gonio {st?.auto_goniometry ? "ON" : "OFF"}
        </button>
        <Button data-testid="tmsi-reset" onClick={() => resetM.mutate()} variant="outline" className="h-9 gap-1.5 rounded-sm ml-auto"><ArrowsClockwise size={13} /> RàZ</Button>
      </div>
      {recording && (
        <div className="flex items-end gap-2" data-testid="tmsi-observe-row">
          <div className="flex-1"><label className="text-[9px] uppercase tracking-wider text-muted-foreground">Injecter des TMSI paginées (test / pont manuel)</label>
            <Input data-testid="tmsi-observe" value={obs} onChange={(e) => setObs(e.target.value)} placeholder="aaaa1111 bbbb2222 …" className="h-8 rounded-sm text-xs mono mt-0.5" /></div>
          <Button data-testid="tmsi-observe-btn" size="sm" onClick={() => obsM.mutate(undefined)} disabled={!obs.trim()} className="h-8 rounded-sm">Ajouter</Button>
        </div>
      )}

      <div className="grid grid-cols-3 gap-2">
        <Stat label="Tours" value={st?.round_count || 0} />
        <Stat label="Candidats" value={st?.candidate_count || 0} tone={st?.candidate_count ? "text-signal-alert" : "text-foreground"} />
        <Stat label="Flux live" value={live?.count || 0} tone={live?.listening ? "text-signal-active" : "text-foreground"} />
      </div>

      {st?.candidates?.length > 0 && (
        <div className="border border-signal-alert/40 bg-signal-alert/5 rounded-sm p-2 space-y-1.5" data-testid="tmsi-candidates">
          <div className="text-[9px] uppercase tracking-wider text-signal-alert">TMSI candidate(s) — cliquez pour verrouiller & surveiller</div>
          <div className="flex flex-wrap gap-1.5">{st.candidates.map((c) => {
            const ctx = st.candidate_contexts?.[c];
            return (
              <button key={c} data-testid={`tmsi-candidate-${c}`} onClick={() => targetM.mutate(c)}
                className="mono text-sm font-bold px-2 py-0.5 rounded-sm bg-signal-alert/15 text-signal-alert border border-signal-alert/40 hover:bg-signal-alert/25 transition-colors flex items-center gap-1">
                {c}{ctx?.operator ? <span className="text-[9px] font-normal text-muted-foreground">{ctx.operator}</span> : null}
              </button>
            );
          })}</div>
        </div>
      )}

      {/* live paging feed */}
      <div data-testid="tmsi-live-feed">
        <div className="text-[9px] uppercase tracking-wider text-muted-foreground flex items-center gap-1.5 mb-1">
          <Broadcast size={12} className={live?.listening ? "text-signal-active" : "text-muted-foreground"} /> Flux de paging live ({feed.length})
        </div>
        <ScrollArea className="h-40 border border-border/50 rounded-sm">
          <div className="p-1.5 space-y-1">
            {feed.length === 0 ? (
              <div className="text-[10px] text-muted-foreground text-center py-6">Aucune identité paginée. Le paging live arrive de la capture (grgsm_livemon, local) ; injectez manuellement pour tester.</div>
            ) : feed.map((it, i) => (
              <div key={`${it.norm}-${i}`} data-testid={`tmsi-feed-${it.norm}`} className="mono text-[10px] flex items-center gap-2 px-1.5 py-1 rounded-sm hover:bg-white/5">
                <span className={`px-1 rounded-sm text-[8px] uppercase ${it.type === "imsi" ? "bg-primary/15 text-primary" : "bg-signal-warning/15 text-signal-warning"}`}>{it.type}</span>
                <span className="text-foreground truncate max-w-[130px]">{it.value}</span>
                {it.operator && <span className="text-muted-foreground truncate">{it.operator}</span>}
                {it.lac != null && <span className="text-muted-foreground">LAC {it.lac}</span>}
                {it.type === "tmsi" && (
                  <div className="ml-auto flex items-center gap-1">
                    <button data-testid={`tmsi-feed-add-${it.norm}`} onClick={() => obsM.mutate([it.norm])} className="text-[9px] px-1 py-0.5 rounded-sm border border-border text-muted-foreground hover:text-foreground">+ tour</button>
                    <button data-testid={`tmsi-feed-target-${it.norm}`} onClick={() => targetM.mutate(it.norm)} className="text-[9px] px-1 py-0.5 rounded-sm border border-signal-alert/40 text-signal-alert hover:bg-signal-alert/10">cible</button>
                  </div>
                )}
              </div>
            ))}
          </div>
        </ScrollArea>
      </div>

      <div className="space-y-1" data-testid="tmsi-rounds">
        {(st?.rounds || []).map((r) => (
          <div key={r.id} className="mono text-[10px] border border-border/50 rounded-sm px-2 py-1 flex items-center gap-2">
            <span className="text-primary shrink-0">Tour #{r.id}</span>{r.note && <span className="text-muted-foreground shrink-0">{r.note}</span>}
            <span className="text-muted-foreground shrink-0">{r.count} TMSI</span>
            <span className="text-foreground/60 truncate ml-auto">{r.tmsis.slice(0, 12).join(" ")}{r.tmsis.length > 12 ? "…" : ""}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

export default function TmsiTools() {
  return (
    <div className="flex flex-col h-full min-h-0" data-testid="tmsi-page">
      <div className="px-4 py-2.5 border-b border-border flex items-center gap-3">
        <IdentificationCard size={16} className="text-primary" weight="duotone" />
        <span className="text-sm font-semibold">TMSI / Identités</span>
        <span className="text-[10px] mono text-muted-foreground">décodeur EAP-SIM/AKA · mappeur MSISDN→TMSI · flux live</span>
      </div>
      <ScrollArea className="flex-1">
        <div className="p-4 grid grid-cols-1 xl:grid-cols-2 gap-4 max-w-6xl">
          <DecoderCard />
          <MapperCard />
        </div>
      </ScrollArea>
    </div>
  );
}
