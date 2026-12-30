import React, { useState, useRef, useEffect } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useSession } from "@/context/SessionContext";
import { Textarea } from "@/components/ui/textarea";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { Input } from "@/components/ui/input";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Select, SelectContent, SelectGroup, SelectItem, SelectLabel, SelectTrigger, SelectValue } from "@/components/ui/select";
import { EmptyState } from "@/components/EmptyState";
import { Brain, PaperPlaneRight, Sparkle, ShieldCheck, Gear, Cpu, WarningCircle, Lightning, CheckCircle, XCircle, Crosshair } from "@phosphor-icons/react";
import { toast } from "sonner";

const ENGINES = [
  { id: "auto", label: "Auto", hint: "Ollama local s'il tourne, sinon le modèle cloud choisi" },
  { id: "local", label: "Local", hint: "Toujours Ollama local — aucune donnée ne sort de la machine" },
  { id: "cloud", label: "Cloud", hint: "Toujours le modèle cloud choisi" },
];
const engineName = (s) => (s?.provider === "ollama" ? `Ollama · ${s.model}`
  : s?.provider === "emergent" ? `Cloud · ${s.cloud_label}` : "IA hors ligne");

const SEV = { critical: "text-signal-alert border-signal-alert/40 bg-signal-alert/10", warning: "text-signal-warning border-signal-warning/40 bg-signal-warning/10", info: "text-signal-active border-signal-active/40 bg-signal-active/10" };

function ActionCard({ a, onRun, running, result }) {
  return (
    <div data-testid={`ai-action-${a.action_type}`} className={`border rounded-sm p-2.5 ${SEV[a.severity] || SEV.info}`}>
      <div className="flex items-start gap-2">
        <ShieldCheck size={15} className="mt-0.5 shrink-0" />
        <div className="flex-1 min-w-0">
          <div className="text-xs font-semibold">{a.title || a.action_type}</div>
          {a.description && <div className="text-[11px] text-muted-foreground mt-0.5">{a.description}</div>}
        </div>
        <Button size="sm" data-testid={`ai-run-${a.action_type}`} onClick={() => onRun(a)} disabled={running || result?.ok}
          className="h-6 px-2 rounded-sm text-[10px] shrink-0">
          {result ? (result.ok ? "Fait" : "Réessayer") : "Exécuter"}
        </Button>
      </div>
      {result && (
        <div className={`mt-1.5 text-[10px] mono flex items-center gap-1 ${result.ok ? "text-signal-active" : "text-signal-warning"}`}>
          {result.ok ? <CheckCircle size={11} /> : <XCircle size={11} />}
          {typeof result.result === "string" ? result.result : (result.result?.hint || JSON.stringify(result.result))}
        </div>
      )}
    </div>
  );
}

export default function AiAssistant() {
  const qc = useQueryClient();
  const { activeId } = useSession();
  const [messages, setMessages] = useState([]);   // {role, content, actions?}
  const [input, setInput] = useState("");
  const [showCfg, setShowCfg] = useState(false);
  const [baseUrl, setBaseUrl] = useState("");
  const [model, setModel] = useState("");
  const [autoDef, setAutoDef] = useState(false);
  const [hydrated, setHydrated] = useState(false);
  const [actionResults, setActionResults] = useState({});
  const listRef = useRef(null);

  const { data: st } = useQuery({ queryKey: ["ai-status"], queryFn: api.aiStatus, refetchInterval: 5000 });

  useEffect(() => {
    if (st && !hydrated) {
      setBaseUrl(st.base_url || "http://localhost:11434");
      setModel(st.model || "mistral");
      setAutoDef(!!st.auto_defense);
      setHydrated(true);
    }
  }, [st, hydrated]);
  useEffect(() => { if (listRef.current) listRef.current.scrollTop = listRef.current.scrollHeight; }, [messages]);

  const pushAuto = (auto) => {
    if (auto?.length) setMessages((m) => [...m, { role: "system", content: `Actions défensives auto-exécutées : ${auto.map((x) => x.action_type).join(", ")}` }]);
  };

  const chatM = useMutation({
    mutationFn: (text) => api.aiChat({ session_id: activeId, message: text, history: messages.filter((m) => m.role !== "system").slice(-8) }),
    onSuccess: (r) => { setMessages((m) => [...m, { role: "assistant", content: r.reply, actions: r.actions || [], engine: r.engine_used }]); pushAuto(r.auto_executed); },
    onError: (e) => { setMessages((m) => [...m, { role: "assistant", content: "", error: e?.response?.data?.detail || "Erreur IA" }]); },
  });
  const engineM = useMutation({
    mutationFn: (patch) => api.aiConfig(patch),
    onSuccess: (r) => {
      qc.setQueryData(["ai-status"], r);
      if (r.ready) toast.success(`Moteur IA : ${engineName(r)}`);
      else toast.warning("Aucun moteur IA disponible avec ce réglage");
    },
    onError: (e) => toast.error(e?.response?.data?.detail || "Changement de moteur impossible"),
  });
  const analyzeM = useMutation({
    mutationFn: () => api.aiAnalyze({ session_id: activeId }),
    onSuccess: (r) => { setMessages((m) => [...m, { role: "user", content: "Analyse la session en cours." }, { role: "assistant", content: r.reply, actions: r.actions || [], engine: r.engine_used }]); pushAuto(r.auto_executed); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Analyse impossible"),
  });
  const saveCfgM = useMutation({
    mutationFn: () => api.aiConfig({ base_url: baseUrl, model, auto_defense: autoDef }),
    onSuccess: () => { toast.success("Configuration IA enregistrée"); qc.invalidateQueries({ queryKey: ["ai-status"] }); setShowCfg(false); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Erreur de configuration"),
  });
  const actionM = useMutation({
    mutationFn: (a) => api.aiAction({ action: a, session_id: activeId }),
    onSuccess: (r, a) => { setActionResults((p) => ({ ...p, [a.action_type]: r })); r.ok ? toast.success(r.result) : toast.warning(typeof r.result === "string" ? r.result : "Action non exécutée"); },
  });
  const gonioM = useMutation({
    mutationFn: () => api.aiAction({ action: { action_type: "start_goniometry", title: "Radiogoniométrie manuelle", description: "Localisation KrakenSDR déclenchée manuellement" }, session_id: activeId }),
    onSuccess: (r) => { toast.success(r.result || "Goniométrie déclenchée"); setMessages((m) => [...m, { role: "system", content: r.result || "Radiogoniométrie KrakenSDR déclenchée" }]); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Goniométrie impossible"),
  });

  const send = () => {
    const text = input.trim();
    if (!text || chatM.isPending) return;
    setMessages((m) => [...m, { role: "user", content: text }]);
    setInput("");
    chatM.mutate(text);
  };

  const ready = !!st?.ready;
  const provider = st?.provider;
  const engine = st?.engine || "auto";
  const engineLabel = engineName(st);
  const cloudModels = st?.cloud_models || [];
  const families = [...new Set(cloudModels.map((m) => m.family))];
  const busy = chatM.isPending || analyzeM.isPending;

  return (
    <div className="flex flex-col h-full min-h-0" data-testid="ai-page">
      {/* Header */}
      <div className="px-4 py-2.5 border-b border-border flex items-center gap-3 flex-wrap">
        <Brain size={16} className="text-primary" weight="duotone" />
        <span className="text-sm font-semibold">Assistant IA</span>
        <span data-testid="ai-status" className={`text-[10px] mono px-1.5 py-0.5 rounded-sm border flex items-center gap-1 ${ready
          ? "border-signal-active/40 text-signal-active"
          : "border-border text-muted-foreground"}`}>
          <Cpu size={11} /> {engineLabel}
        </span>
        <div className="flex items-center gap-1 text-[10px] mono" data-testid="ai-engine-toggle">
          {ENGINES.map((e) => (
            <button key={e.id} data-testid={`ai-engine-${e.id}`} title={e.hint} disabled={engineM.isPending}
              onClick={() => engineM.mutate({ engine: e.id })}
              className={`px-2 py-1 rounded-sm border transition-colors ${engine === e.id ? "border-primary text-primary" : "border-border text-muted-foreground hover:text-foreground"}`}>
              {e.label}
            </button>
          ))}
        </div>
        <Select value={st?.cloud_model || ""} onValueChange={(v) => engineM.mutate({ cloud_model: v })}
          disabled={!st?.cloud_available || engineM.isPending}>
          <SelectTrigger data-testid="ai-cloud-model" title="Modèle cloud utilisé par l'assistant"
            className="h-7 w-44 rounded-sm text-[11px] mono bg-surface border-border"><SelectValue placeholder="Modèle cloud" /></SelectTrigger>
          <SelectContent className="bg-surface-elevated border-border">
            {families.map((f) => (
              <SelectGroup key={f}>
                <SelectLabel className="text-[9px] uppercase tracking-wider text-muted-foreground">{f}</SelectLabel>
                {cloudModels.filter((m) => m.family === f).map((m) => (
                  <SelectItem key={m.id} value={m.id} data-testid={`ai-cloud-model-${m.id}`} className="text-xs mono">{m.label}</SelectItem>
                ))}
              </SelectGroup>
            ))}
          </SelectContent>
        </Select>
        {autoDef && <span className="text-[10px] mono px-1.5 py-0.5 rounded-sm border border-signal-alert/40 text-signal-alert flex items-center gap-1"><Lightning size={11} weight="fill" /> Défense auto</span>}
        <div className="ml-auto flex items-center gap-2">
          <Button data-testid="ai-goniometry" size="sm" variant="outline" onClick={() => gonioM.mutate()} disabled={gonioM.isPending}
            className="h-7 gap-1.5 rounded-sm text-[11px]"><Crosshair size={13} /> Goniométrie</Button>
          <Button data-testid="ai-analyze" size="sm" variant="outline" onClick={() => analyzeM.mutate()} disabled={busy || !ready}
            className="h-7 gap-1.5 rounded-sm text-[11px]"><Sparkle size={13} /> Analyser la session</Button>
          <button data-testid="ai-config-btn" onClick={() => setShowCfg((v) => !v)}
            className={`w-7 h-7 flex items-center justify-center rounded-sm border border-border hover:bg-white/5 transition-colors ${showCfg ? "text-primary" : "text-muted-foreground"}`}>
            <Gear size={15} />
          </button>
        </div>
      </div>

      {/* Config panel */}
      {showCfg && (
        <div className="px-4 py-3 border-b border-border bg-surface space-y-3" data-testid="ai-config">
          <div className="flex items-end gap-3 flex-wrap">
            <div className="w-64">
              <label className="text-[9px] uppercase tracking-wider text-muted-foreground">URL Ollama (local)</label>
              <Input data-testid="ai-base-url" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)}
                className="h-9 rounded-sm text-xs mono mt-0.5" placeholder="http://localhost:11434" />
            </div>
            <div className="w-48">
              <label className="text-[9px] uppercase tracking-wider text-muted-foreground">Modèle</label>
              {st?.models?.length ? (
                <Select value={model} onValueChange={setModel}>
                  <SelectTrigger data-testid="ai-model" className="h-9 mt-0.5 rounded-sm text-xs mono bg-surface border-border"><SelectValue /></SelectTrigger>
                  <SelectContent className="bg-surface-elevated border-border">
                    {st.models.map((m) => <SelectItem key={m} value={m} className="text-xs mono">{m}</SelectItem>)}
                  </SelectContent>
                </Select>
              ) : (
                <Input data-testid="ai-model" value={model} onChange={(e) => setModel(e.target.value)} className="h-9 rounded-sm text-xs mono mt-0.5" placeholder="mistral" />
              )}
            </div>
            <div className="flex items-center gap-2 pb-1.5">
              <Switch data-testid="ai-auto-defense" checked={autoDef} onCheckedChange={setAutoDef} />
              <span className="text-xs">Défense automatique <span className="text-muted-foreground">(exécute les actions sûres)</span></span>
            </div>
            <Button data-testid="ai-save-config" size="sm" onClick={() => saveCfgM.mutate()} disabled={saveCfgM.isPending} className="h-9 rounded-sm">Enregistrer</Button>
          </div>
          <p className="text-[10px] text-muted-foreground">Moteur <span className="mono">Auto</span> : si Ollama tourne sur votre machine, l'IA reste 100% locale (aucune donnée ne sort) ; sinon elle bascule sur le modèle cloud choisi ({st?.cloud_label || "—"}). <span className="mono">Local</span> force Ollama, <span className="mono">Cloud</span> force le modèle cloud. Pour le mode local : installez Ollama puis <span className="mono">ollama pull {model || "mistral"}</span>.</p>
        </div>
      )}

      <div className="flex-1 flex min-h-0">
        {/* Chat */}
        <div className="flex-1 flex flex-col min-w-0 border-r border-border">
          <div ref={listRef} className="flex-1 overflow-y-auto p-4 space-y-4 custom-scrollbar" data-testid="ai-messages">
            {messages.length === 0 && !busy && (
              ready ? (
                <div className="max-w-md mx-auto text-center pt-12 text-muted-foreground">
                  <Brain size={30} weight="duotone" className="mx-auto mb-3 text-primary/60" />
                  <p className="text-sm text-foreground mb-1" data-testid="ai-ready">Assistant analyste prêt ({provider === "ollama" ? "Ollama local" : engineLabel})</p>
                  <p className="text-[11px]">Posez une question sur la session, ou cliquez « Analyser la session » pour un diagnostic des menaces et des actions défensives.</p>
                </div>
              ) : (
                <EmptyState testid="ai-unavailable" icon={Cpu} code="IA HORS LIGNE"
                  title="Assistant IA indisponible"
                  description={engine === "local"
                    ? `Moteur réglé sur « Local » mais Ollama est injoignable. Lancez Ollama et « ollama pull ${st?.model || "mistral"} », ou repassez le moteur sur Auto / Cloud.`
                    : `Aucun moteur IA disponible : ni Ollama local, ni clé LLM cloud. Installez Ollama et « ollama pull ${st?.model || "mistral"} », ou configurez la clé cloud EMERGENT_LLM_KEY côté serveur.`}
                  action={<span className="mono text-[11px] text-muted-foreground">{st?.base_url}</span>} />
              )
            )}
            {messages.map((m, i) => (
              <MessageBubble key={i} m={m} onRun={actionM.mutate} running={actionM.isPending} results={actionResults} />
            ))}
            {busy && (
              <div className="flex items-center gap-2 text-[11px] text-muted-foreground" data-testid="ai-thinking">
                <span className="w-1.5 h-1.5 rounded-full bg-primary animate-pulse" /> L'assistant analyse…
              </div>
            )}
          </div>

          {/* Input */}
          <div className="p-3 border-t border-border">
            <div className="relative flex items-end w-full bg-surface border border-border rounded-sm focus-within:border-white/30 transition-colors">
              <Textarea data-testid="ai-input" value={input} onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
                placeholder={ready ? "Posez une question sur les menaces, cellules, chiffrement…" : "IA hors ligne — installez Ollama ou configurez la clé cloud"}
                className="min-h-[52px] max-h-40 resize-none bg-transparent border-0 text-sm focus-visible:ring-0 pr-12" />
              <button data-testid="ai-send" onClick={send} disabled={!input.trim() || busy}
                className="absolute right-2 bottom-2 w-8 h-8 flex items-center justify-center rounded-sm bg-white/10 text-foreground hover:bg-primary transition-colors disabled:opacity-40">
                <PaperPlaneRight size={15} weight="fill" />
              </button>
            </div>
          </div>
        </div>

        {/* Context sidebar */}
        <ContextPanel st={st} activeId={activeId} />
      </div>
    </div>
  );
}

function MessageBubble({ m, onRun, running, results }) {
  if (m.role === "system") {
    return <div className="text-center text-[10px] mono text-signal-active" data-testid="ai-system">✓ {m.content}</div>;
  }
  if (m.role === "user") {
    return (
      <div className="flex justify-end" data-testid="ai-msg-user">
        <div className="max-w-[80%] bg-white/5 border border-border rounded-sm p-3 text-sm text-foreground whitespace-pre-wrap">{m.content}</div>
      </div>
    );
  }
  return (
    <div className="flex justify-start" data-testid="ai-msg-assistant">
      <div className="max-w-[85%] flex flex-col gap-2">
        <div className="w-6 h-6 rounded-sm bg-primary/20 border border-primary/30 flex items-center justify-center text-primary"><Brain size={14} /></div>
        {m.error ? (
          <div className="text-sm text-signal-alert flex items-center gap-1.5"><WarningCircle size={14} /> {m.error}</div>
        ) : (
          <div className="text-sm text-foreground/90 whitespace-pre-wrap leading-relaxed">{m.content}</div>
        )}
        {m.engine && <div className="text-[9px] mono text-muted-foreground" data-testid="ai-msg-engine">via {m.engine}</div>}
        {m.actions?.length > 0 && (
          <div className="space-y-1.5 mt-1">
            <div className="text-[10px] uppercase tracking-wider text-muted-foreground">Actions défensives proposées</div>
            {m.actions.map((a, i) => <ActionCard key={i} a={a} onRun={onRun} running={running} result={results[a.action_type]} />)}
          </div>
        )}
      </div>
    </div>
  );
}

function ContextPanel({ st }) {
  return (
    <div className="w-72 shrink-0 hidden lg:flex flex-col bg-surface" data-testid="ai-context">
      <div className="h-10 flex items-center px-4 border-b border-border text-[10px] mono tracking-widest uppercase text-muted-foreground">Contexte & moteur</div>
      <ScrollArea className="flex-1">
        <div className="p-3 space-y-2">
          <Chip label="Moteur" value={st?.provider === "ollama" ? "Ollama (local)" : st?.provider === "emergent" ? `Cloud · ${st?.cloud_label}` : "hors ligne"} ok={st?.ready} />
          <Chip label="Réglage" value={{ auto: "Auto · local, sinon cloud", local: "Local forcé (Ollama)", cloud: "Cloud forcé" }[st?.engine || "auto"]} />
          <Chip label="Modèle" value={st?.provider === "emergent" ? st?.cloud_model : st?.model} ok={st?.ready} />
          <Chip label="Endpoint" value={st?.provider === "emergent" ? "Emergent LLM (cloud)" : st?.base_url} />
          <Chip label="Ollama local" value={st?.installed ? ((st?.models || []).join(", ") || "aucun modèle") : "hors ligne"} ok={st?.installed} />
          <div className="border border-border rounded-sm p-2.5 mt-2">
            <div className="text-[10px] text-muted-foreground uppercase mono mb-1.5 flex items-center gap-1.5"><ShieldCheck size={12} /> Capacités</div>
            <ul className="text-[11px] text-muted-foreground space-y-1 leading-snug">
              <li>· Analyse & explication des menaces réelles</li>
              <li>· Q&R sur la session (cellules, A5/0, IMSI, paging)</li>
              <li>· Synthèse de rapport de terrain</li>
              <li>· Décisions de protection (Station, alerte webhook, flag Rogue)</li>
              <li>· Auto-goniométrie KrakenSDR sur Rogue BTS confirmée (position estimée)</li>
            </ul>
          </div>
        </div>
      </ScrollArea>
    </div>
  );
}

function Chip({ label, value, ok }) {
  return (
    <div className="bg-background border border-border rounded-sm p-2.5 flex flex-col gap-1">
      <span className="text-[10px] text-muted-foreground uppercase mono flex items-center gap-2">
        {ok !== undefined && <span className={`w-2 h-2 rounded-full ${ok ? "bg-signal-trusted" : "bg-muted-foreground"}`} />}
        {label}
      </span>
      <span className="text-xs text-foreground mono truncate">{value || "—"}</span>
    </div>
  );
}
