import React, { useState } from "react";
import { useQuery, useMutation } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useSession } from "@/context/SessionContext";
import { EmptyState } from "@/components/common";
import { fmtBytes, fmtDate, copyToClipboard } from "@/lib/format";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Fingerprint, ShieldCheck, Copy, SealCheck, CheckCircle, XCircle, Hash } from "@phosphor-icons/react";
import { toast } from "sonner";

function Card({ title, icon: Icon, children }) {
  return (
    <div className="border border-border bg-surface rounded-sm flex flex-col">
      <div className="px-3 py-2 border-b border-border flex items-center gap-2">
        {Icon && <Icon size={15} className="text-primary" />}
        <span className="text-xs font-semibold uppercase tracking-wide">{title}</span>
      </div>
      <div className="p-3">{children}</div>
    </div>
  );
}

function HashRow({ algo, value }) {
  return (
    <div className="flex items-center gap-2 py-1 border-b border-border/40 last:border-0">
      <span className="text-[10px] uppercase text-muted-foreground w-14 shrink-0 mono">{algo}</span>
      <span className="mono text-[10px] text-signal-active break-all flex-1">{value}</span>
      <button onClick={async () => { const ok = await copyToClipboard(value); toast[ok ? "success" : "error"](ok ? "Copié" : "Copie impossible"); }}
        className="text-muted-foreground hover:text-foreground shrink-0"><Copy size={12} /></button>
    </div>
  );
}

export default function Integrity() {
  const { active } = useSession();
  const id = active?.id;
  const [text, setText] = useState("");
  const [idval, setIdval] = useState("");
  const [expected, setExpected] = useState("");
  const [artifactId, setArtifactId] = useState("");

  const { data: integ, refetch } = useQuery({
    queryKey: ["integrity", id], queryFn: () => api.sessionIntegrity(id), enabled: !!id,
  });

  const hashM = useMutation({ mutationFn: (d) => api.cryptoHash(d) });
  const idM = useMutation({ mutationFn: (v) => api.cryptoIdentify(v) });
  const verifyM = useMutation({
    mutationFn: () => api.cryptoVerify(artifactId, expected),
    onError: (e) => toast.error(e?.response?.data?.detail || "Vérification impossible"),
  });

  if (!active) return <EmptyState />;
  const artifacts = integ?.manifest?.artifacts || [];

  return (
    <div className="flex flex-col h-full">
      <div className="shrink-0 flex items-center gap-2 px-4 py-2 border-b border-border bg-signal-trusted/5">
        <ShieldCheck size={16} className="text-signal-trusted shrink-0" />
        <p className="text-[11px] text-muted-foreground">
          <span className="text-signal-trusted font-medium">Crypto & Intégrité — usage légal</span> : empreintes SHA-256/512 pour
          preuve de non-altération (chaîne de custody), vérification et identification de hash.
          <span className="text-foreground/70"> Un hash est à sens unique : aucun « décodage » ni cassage de clé n'est possible/permis.</span>
        </p>
      </div>

      <ScrollArea className="flex-1">
        <div className="p-4 grid grid-cols-1 lg:grid-cols-2 gap-4 max-w-6xl">
          {/* Manifest */}
          <Card title="Empreinte d'intégrité de la session" icon={SealCheck}>
            <div className="flex items-center justify-between mb-2">
              <span className="text-[11px] text-muted-foreground">{integ?.manifest ? `${integ.manifest.observations} obs · ${integ.manifest.cells} cellules · ${integ.manifest.events} évts` : "…"}</span>
              <Button data-testid="integrity-refresh" size="sm" variant="outline" className="h-7 rounded-sm text-xs border-border" onClick={() => refetch()}>Recalculer</Button>
            </div>
            {integ?.manifest_sha256 && (
              <div className="mb-3 p-2 rounded-sm bg-surface-elevated border border-border">
                <div className="flex items-center gap-2">
                  <span className="text-[10px] uppercase text-muted-foreground mono">Manifest SHA-256</span>
                  <button onClick={async () => { await copyToClipboard(integ.manifest_sha256); toast.success("Copié"); }} className="ml-auto text-muted-foreground hover:text-foreground"><Copy size={12} /></button>
                </div>
                <p className="mono text-[10px] text-signal-active break-all mt-1" data-testid="manifest-hash">{integ.manifest_sha256}</p>
                <p className="text-[9px] text-muted-foreground mt-1">Généré {fmtDate(integ.manifest.generated_at)}</p>
              </div>
            )}
            <div className="space-y-2" data-testid="integrity-artifacts">
              {artifacts.length === 0 && <div className="text-[11px] text-muted-foreground">Aucun artefact. Génère un PCAP dans « Capture Wireshark ».</div>}
              {artifacts.map((a) => (
                <div key={a.artifact_id} className="p-2 rounded-sm border border-border">
                  <div className="mono text-[11px] text-foreground/80">{a.filename} <span className="text-muted-foreground">· {a.size ? fmtBytes(a.size) : "absent"}</span></div>
                  {a.sha256 && <HashRow algo="sha256" value={a.sha256} />}
                  {a.sha512 && <HashRow algo="sha512" value={a.sha512} />}
                </div>
              ))}
            </div>
          </Card>

          {/* Verify */}
          <Card title="Vérifier l'intégrité d'un artefact" icon={ShieldCheck}>
            <p className="text-[11px] text-muted-foreground mb-3">Colle un SHA-256/512 attendu et compare-le au fichier réel (détection d'altération).</p>
            <Select value={artifactId} onValueChange={setArtifactId}>
              <SelectTrigger data-testid="verify-artifact" className="h-8 bg-surface-elevated border-border rounded-sm text-xs mb-2"><SelectValue placeholder="Choisir un artefact" /></SelectTrigger>
              <SelectContent className="bg-surface-elevated border-border">
                {artifacts.map((a) => <SelectItem key={a.artifact_id} value={a.artifact_id}>{a.filename}</SelectItem>)}
              </SelectContent>
            </Select>
            <Input data-testid="verify-expected" value={expected} onChange={(e) => setExpected(e.target.value)} placeholder="SHA-256 / SHA-512 attendu…" className="h-8 bg-surface-elevated border-border rounded-sm mono text-[10px] mb-2" />
            <Button data-testid="verify-btn" size="sm" disabled={!artifactId || !expected || verifyM.isPending} onClick={() => verifyM.mutate()} className="h-8 rounded-sm text-xs w-full">Vérifier</Button>
            {verifyM.data && (
              <div className={`mt-3 flex items-center gap-2 p-2 rounded-sm border text-xs ${verifyM.data.match ? "border-signal-trusted/40 bg-signal-trusted/10 text-signal-trusted" : "border-signal-alert/40 bg-signal-alert/10 text-signal-alert"}`} data-testid="verify-result">
                {verifyM.data.match ? <CheckCircle size={16} /> : <XCircle size={16} />}
                {verifyM.data.match ? "Intégrité confirmée — le fichier correspond" : "ALERTE — empreinte différente (fichier modifié / mauvais hash)"}
                <span className="ml-auto mono text-[10px] text-muted-foreground">{verifyM.data.algo}</span>
              </div>
            )}
          </Card>

          {/* Hash tool */}
          <Card title="Calculateur de hash" icon={Hash}>
            <Textarea data-testid="hash-input" value={text} onChange={(e) => setText(e.target.value)} placeholder="Texte à hacher…" className="bg-surface-elevated border-border rounded-sm text-xs h-20 mb-2" />
            <Button data-testid="hash-btn" size="sm" disabled={!text || hashM.isPending} onClick={() => hashM.mutate(text)} className="h-8 rounded-sm text-xs w-full mb-3">Calculer les empreintes</Button>
            {hashM.data && (
              <div className="p-2 rounded-sm bg-surface-elevated border border-border" data-testid="hash-result">
                <HashRow algo="md5" value={hashM.data.md5} />
                <HashRow algo="sha1" value={hashM.data.sha1} />
                <HashRow algo="sha256" value={hashM.data.sha256} />
                <HashRow algo="sha512" value={hashM.data.sha512} />
              </div>
            )}
          </Card>

          {/* Identify */}
          <Card title="Identificateur de hash" icon={Fingerprint}>
            <p className="text-[11px] text-muted-foreground mb-2">Devine le type d'un hash à partir de sa longueur/charset (indicatif).</p>
            <div className="flex gap-2 mb-3">
              <Input data-testid="identify-input" value={idval} onChange={(e) => setIdval(e.target.value)} placeholder="Colle un hash…" className="h-8 bg-surface-elevated border-border rounded-sm mono text-[10px]" />
              <Button data-testid="identify-btn" size="sm" disabled={!idval || idM.isPending} onClick={() => idM.mutate(idval)} className="h-8 rounded-sm text-xs">Identifier</Button>
            </div>
            {idM.data && (
              <div className="p-2 rounded-sm bg-surface-elevated border border-border text-xs" data-testid="identify-result">
                <div className="mono text-[10px] text-muted-foreground">longueur {idM.data.length} · {idM.data.is_hex ? "hex" : "non-hex"}</div>
                <div className="flex flex-wrap gap-1.5 mt-1.5">
                  {idM.data.candidates.length ? idM.data.candidates.map((c) => (
                    <span key={c} className="text-[10px] mono px-1.5 py-0.5 rounded-sm border border-border text-signal-active">{c}</span>
                  )) : <span className="text-[11px] text-muted-foreground">Aucun type standard reconnu</span>}
                </div>
              </div>
            )}
          </Card>
        </div>
      </ScrollArea>
    </div>
  );
}
