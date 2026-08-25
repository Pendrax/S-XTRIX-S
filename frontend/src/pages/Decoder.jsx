import React, { useState, useEffect } from "react";
import { Link } from "react-router-dom";
import { useQuery, useMutation } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useSession } from "@/context/SessionContext";
import { EmptyState } from "@/components/common";
import { operatorColor, fmtTime, copyToClipboard } from "@/lib/format";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { CaretDown, ShieldCheck, MagnifyingGlass, Binary, DownloadSimple, Copy, FileAudio } from "@phosphor-icons/react";
import { toast } from "sonner";

const val = (v) => (v && typeof v === "object" ? JSON.stringify(v) : String(v));

function Section({ s, defaultOpen }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <Collapsible open={open} onOpenChange={setOpen} className="border border-border rounded-sm bg-surface">
      <CollapsibleTrigger asChild>
        <button data-testid={`decode-section-${s.title}`}
          className="w-full flex items-center gap-2 px-3 py-2 hover:bg-white/5 transition-colors">
          <CaretDown size={13} className={`transition-transform ${open ? "" : "-rotate-90"} text-muted-foreground`} />
          <span className="text-xs font-semibold text-left flex-1">{s.title}</span>
          {s.badge ? <span className="text-[10px] mono px-1.5 py-0.5 rounded-sm bg-surface-elevated text-signal-active border border-border">{s.badge}</span> : null}
        </button>
      </CollapsibleTrigger>
      <CollapsibleContent>
        <div className="px-3 pb-2 border-t border-border/60">
          {s.fields.map(([k, v]) => (
            <div key={k} className="flex items-start gap-3 py-1 text-xs border-b border-border/30 last:border-0">
              <span className="text-muted-foreground w-52 shrink-0">{k}</span>
              <span className="mono text-foreground/90 break-all">{val(v)}</span>
            </div>
          ))}
        </div>
      </CollapsibleContent>
    </Collapsible>
  );
}

function DecodeTree({ sections }) {
  if (!sections?.length) return null;
  return (
    <div className="space-y-2" data-testid="decode-tree">
      {sections.map((s, i) => <Section key={s.title} s={s} defaultOpen={i < 4} />)}
    </div>
  );
}

export default function Decoder() {
  const { active } = useSession();
  const id = active?.id;
  const [q, setQ] = useState("");
  const [selected, setSelected] = useState(null);
  const [hex, setHex] = useState("");

  const { data: cells = [] } = useQuery({
    queryKey: ["cells-decode", id, q],
    queryFn: () => api.cells({ session_id: id, ...(q ? { q } : {}) }),
    enabled: !!id, refetchInterval: 4000,
  });
  const { data: transcript } = useQuery({
    queryKey: ["cell-transcript", selected],
    queryFn: () => api.cellTranscript(selected),
    enabled: !!selected,
  });
  const { data: stream = [] } = useQuery({
    queryKey: ["session-transcript", id],
    queryFn: () => api.sessionTranscript(id, 120),
    enabled: !!id, refetchInterval: active?.status === "running" ? 2500 : 8000,
  });

  useEffect(() => {
    if (!selected && cells.length) setSelected(cells[0].cell_key);
  }, [cells, selected]);

  useEffect(() => {
    if (transcript?.gsmtap_hex && !hex) setHex(transcript.gsmtap_hex);
  }, [transcript]); // eslint-disable-line

  const decodeM = useMutation({
    mutationFn: (h) => api.decodeGsmtap(h),
    onError: (e) => toast.error(e?.response?.data?.detail || "Décodage impossible"),
  });

  if (!active) return <EmptyState />;

  const pasteResult = decodeM.data;
  const pasteSections = pasteResult ? [
    { title: "En-tête GSMTAP", badge: pasteResult.channel_type, fields: [
      ["Version", pasteResult.version], ["Type", pasteResult.type],
      ["ARFCN", `${pasteResult.arfcn} (${pasteResult.band})`],
      ["Fréquence DL", `${pasteResult.freq_dl_mhz} MHz`],
      ["Fréquence UL", `${pasteResult.freq_ul_mhz} MHz`],
      ["Timeslot", pasteResult.timeslot], ["Canal", pasteResult.channel_type],
      ["Signal", `${pasteResult.signal_dbm} dBm`],
      ["Frame Number", pasteResult.frame_number?.FN],
      ["T1:T2:T3", pasteResult.frame_number?.superframe_hyperframe],
    ]},
    ...(pasteResult.l3 ? [{ title: `GSM RR — ${pasteResult.l3.message_type}`, badge: "L3", fields: [
      ["Protocole", pasteResult.l3.protocol], ["Message", pasteResult.l3.message_type],
      ["Cell Identity", pasteResult.l3.cell_identity ?? "—"],
      ["PLMN", pasteResult.l3.lai?.plmn ?? "—"],
      ["LAC", pasteResult.l3.lai?.lac ?? "—"],
    ]}] : []),
  ] : [];

  return (
    <div className="flex flex-col h-full">
      {/* Legal banner */}
      <div className="shrink-0 flex items-center gap-2 px-4 py-2 border-b border-border bg-signal-trusted/5">
        <ShieldCheck size={16} className="text-signal-trusted shrink-0" />
        <p className="text-[11px] text-muted-foreground">
          <span className="text-signal-trusted font-medium">Décodage 100% passif & légal</span> — métadonnées de
          diffusion BCCH/CCCH uniquement (SI1–SI4, ARFCN, Cell ID, LAI, paramètres cellule, voisinage).
          <span className="text-foreground/70"> Aucun déchiffrement A5, aucune interception de voix/SMS/données usager.</span>
        </p>
        <a href={api.transcriptDownloadUrl(id)} data-testid="export-transcript-btn" className="ml-auto shrink-0">
          <Button size="sm" variant="outline" className="h-7 gap-1.5 rounded-sm border-border text-xs">
            <DownloadSimple size={14} /> Exporter transcription
          </Button>
        </a>
        <Link to="/decoder" data-testid="decode-file-link" className="shrink-0">
          <Button size="sm" variant="outline" className="h-7 gap-1.5 rounded-sm border-border text-xs">
            <FileAudio size={14} /> Décodeur de fichiers
          </Button>
        </Link>
      </div>

      <div className="flex flex-1 min-h-0">
        {/* Left: cells */}
        <div className="w-72 shrink-0 border-r border-border bg-surface flex flex-col min-h-0">
          <div className="p-3 border-b border-border">
            <div className="relative">
              <MagnifyingGlass size={14} className="absolute left-2 top-2.5 text-muted-foreground" />
              <Input data-testid="decode-search" value={q} onChange={(e) => setQ(e.target.value)}
                placeholder="CID, LAC, opérateur…" className="h-8 pl-7 bg-surface-elevated border-border rounded-sm text-xs" />
            </div>
          </div>
          <ScrollArea className="flex-1">
            <div className="p-2 space-y-1" data-testid="decode-cell-list">
              {cells.length === 0 && <div className="text-xs text-muted-foreground text-center py-6">Aucune cellule</div>}
              {cells.map((c) => (
                <button key={c.cell_key} data-testid={`decode-cell-${c.cell_key}`}
                  onClick={() => setSelected(c.cell_key)}
                  className={`w-full text-left px-2 py-1.5 rounded-sm border transition-colors ${selected === c.cell_key ? "border-primary bg-primary/10" : "border-transparent hover:bg-white/5 hover:border-border"}`}>
                  <div className="flex items-center gap-2">
                    <span className="w-2 h-2 rounded-full shrink-0" style={{ background: operatorColor(c.operator) }} />
                    <span className="text-xs font-medium truncate">{c.operator}</span>
                  </div>
                  <div className="mono text-[10px] text-muted-foreground mt-0.5">CID {c.cell_id} · A{c.arfcn} · LAC {c.lac}</div>
                </button>
              ))}
            </div>
          </ScrollArea>
        </div>

        {/* Center: decode tree */}
        <div className="flex-1 min-w-0 flex flex-col min-h-0">
          <div className="px-4 py-2 border-b border-border flex items-center gap-2 shrink-0">
            <Binary size={16} className="text-primary" />
            <span className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Décodage System Information</span>
            {transcript?.gsmtap_hex && (
              <button data-testid="copy-hex-btn" onClick={async () => { const ok = await copyToClipboard(transcript.gsmtap_hex); toast[ok ? "success" : "error"](ok ? "GSMTAP hex copié" : "Copie impossible"); }}
                className="ml-auto flex items-center gap-1 text-[10px] mono text-muted-foreground hover:text-foreground">
                <Copy size={12} /> copier hex
              </button>
            )}
          </div>
          <ScrollArea className="flex-1">
            <div className="p-4">
              {transcript?.gsmtap_hex && (
                <div className="mb-3 p-2 rounded-sm bg-surface border border-border">
                  <span className="text-[10px] uppercase tracking-wider text-muted-foreground">Trame GSMTAP brute</span>
                  <p className="mono text-[10px] text-signal-active break-all mt-1">{transcript.gsmtap_hex}</p>
                </div>
              )}
              <DecodeTree sections={transcript?.sections} />
              {!transcript && <div className="text-xs text-muted-foreground text-center py-10">Sélectionnez une cellule</div>}
            </div>
          </ScrollArea>
        </div>

        {/* Right: transcript stream + paste tool */}
        <div className="w-96 shrink-0 border-l border-border bg-surface flex flex-col min-h-0">
          <div className="px-3 py-2 border-b border-border flex items-center justify-between shrink-0">
            <span className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Transcript BCCH</span>
            <span className="text-[10px] mono text-muted-foreground">{stream.length} msg</span>
          </div>
          <ScrollArea className="flex-1">
            <div className="p-2 mono text-[10px] leading-relaxed" data-testid="transcript-stream">
              {stream.length === 0 && <div className="text-muted-foreground text-center py-6">Aucun message décodé</div>}
              {stream.map((l, i) => (
                <div key={`${l.timestamp}-${l.channel}-${l.message}-${i}`} className="hover:bg-white/5 px-1 py-0.5 rounded-sm">
                  <span className="text-muted-foreground">{fmtTime(l.timestamp)} </span>
                  <span className="text-signal-active">{l.channel}/{l.message}</span>{" "}
                  <span style={{ color: operatorColor(l.operator) }}>{l.operator}</span>
                  <div className="text-foreground/60 pl-1">{l.summary}</div>
                </div>
              ))}
            </div>
          </ScrollArea>

          <div className="p-3 border-t border-border space-y-2">
            <span className="text-[10px] uppercase tracking-wider text-muted-foreground flex items-center gap-1">
              <Binary size={13} /> Décodeur GSMTAP (hex)
            </span>
            <Textarea data-testid="decode-hex-input" value={hex} onChange={(e) => setHex(e.target.value)}
              placeholder="Collez une trame GSMTAP hexadécimale…"
              className="bg-surface-elevated border-border rounded-sm mono text-[10px] h-20 resize-none" />
            <Button data-testid="decode-hex-btn" size="sm" onClick={() => decodeM.mutate(hex)}
              disabled={!hex || decodeM.isPending} className="w-full h-7 rounded-sm text-xs">
              {decodeM.isPending ? "Décodage…" : "Décoder la trame"}
            </Button>
            {pasteResult && (
              <div className="pt-1" data-testid="paste-decode-result">
                <DecodeTree sections={pasteSections} />
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
