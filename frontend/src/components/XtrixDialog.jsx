import React, { useState, useEffect } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger, DialogFooter, DialogDescription } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { CloudArrowDown, PlugsConnected, Plugs, CheckCircle } from "@phosphor-icons/react";
import { fmtDate } from "@/lib/format";
import { toast } from "sonner";

const DEFAULT_URL = "https://mobile-security-scan-5.preview.emergentagent.com";

export function XtrixDialog() {
  const [open, setOpen] = useState(false);
  const [baseUrl, setBaseUrl] = useState(DEFAULT_URL);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const qc = useQueryClient();

  const { data: status } = useQuery({
    queryKey: ["xtrix-status"], queryFn: api.xtrixStatus, refetchInterval: 6000,
  });
  const connected = !!status?.connected;

  useEffect(() => {
    if (status?.base_url) setBaseUrl(status.base_url);
    if (status?.email) setEmail(status.email);
  }, [status?.base_url, status?.email]);

  const connectM = useMutation({
    mutationFn: () => api.xtrixConnect({ base_url: baseUrl.trim(), email: email.trim(), password }),
    onSuccess: () => {
      toast.success("S XTRIX S connecté");
      setPassword("");
      qc.invalidateQueries({ queryKey: ["xtrix-status"] });
    },
    onError: (e) => toast.error(e?.response?.data?.detail || "Connexion refusée"),
  });
  const disconnectM = useMutation({
    mutationFn: () => api.xtrixDisconnect(),
    onSuccess: () => { toast.info("S XTRIX S déconnecté"); qc.invalidateQueries({ queryKey: ["xtrix-status"] }); },
  });

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <button data-testid="xtrix-trigger"
          className="flex items-center gap-1.5 text-xs mono px-2 py-1 rounded-sm border border-border bg-surface-elevated hover:bg-white/5 transition-colors"
          title={connected ? "S XTRIX S connecté" : "Connecter S XTRIX S"}>
          <span className={`w-1.5 h-1.5 rounded-full ${connected ? "bg-signal-trusted animate-pulse-dot" : "bg-signal-unknown"}`} />
          <span className={connected ? "text-signal-trusted" : "text-signal-unknown"}>S XTRIX</span>
        </button>
      </DialogTrigger>
      <DialogContent className="bg-surface border-border sm:max-w-md" data-testid="xtrix-dialog">
        <DialogHeader>
          <DialogTitle className="font-sans flex items-center gap-2">
            <CloudArrowDown size={18} className="text-primary" /> Source S XTRIX S
          </DialogTitle>
          <DialogDescription className="text-xs text-muted-foreground">
            Connectez votre moniteur de cellules S XTRIX S pour importer de <b>vraies</b> cellules détectées (aucune donnée simulée).
          </DialogDescription>
        </DialogHeader>

        {connected ? (
          <div className="space-y-3 py-2">
            <div className="flex items-center gap-2 p-2.5 rounded-sm border border-signal-trusted/40 bg-signal-trusted/5" data-testid="xtrix-connected">
              <CheckCircle size={18} className="text-signal-trusted shrink-0" />
              <div className="text-xs">
                <div className="font-medium text-signal-trusted">Connecté — {status?.email}</div>
                <div className="text-muted-foreground mono text-[10px] mt-0.5 break-all">{status?.base_url}</div>
              </div>
            </div>
            <div className="text-[11px] text-muted-foreground mono space-y-0.5">
              <div>Dernière sync : {status?.last_sync ? fmtDate(status.last_sync) : "—"}{status?.last_count != null ? ` · ${status.last_count} cellules` : ""}</div>
              {status?.last_error && <div className="text-signal-alert">Erreur : {status.last_error}</div>}
            </div>
            <Button data-testid="xtrix-disconnect-btn" variant="destructive" className="w-full rounded-sm gap-1.5"
              onClick={() => disconnectM.mutate()} disabled={disconnectM.isPending}>
              <Plugs size={15} /> Déconnecter
            </Button>
          </div>
        ) : (
          <div className="space-y-3 py-2">
            <div className="space-y-1.5">
              <Label className="text-xs text-muted-foreground">URL S XTRIX S</Label>
              <Input data-testid="xtrix-url-input" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)}
                className="bg-surface-elevated border-border rounded-sm mono text-xs h-8" />
            </div>
            <div className="space-y-1.5">
              <Label className="text-xs text-muted-foreground">Email</Label>
              <Input data-testid="xtrix-email-input" type="email" value={email} onChange={(e) => setEmail(e.target.value)}
                placeholder="vous@exemple.com" className="bg-surface-elevated border-border rounded-sm h-8" />
            </div>
            <div className="space-y-1.5">
              <Label className="text-xs text-muted-foreground">Mot de passe</Label>
              <Input data-testid="xtrix-password-input" type="password" value={password} onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••" className="bg-surface-elevated border-border rounded-sm h-8"
                onKeyDown={(e) => e.key === "Enter" && connectM.mutate()} />
            </div>
            <DialogFooter>
              <Button data-testid="xtrix-connect-btn" onClick={() => connectM.mutate()} disabled={connectM.isPending}
                className="rounded-sm w-full gap-1.5">
                <PlugsConnected size={15} /> {connectM.isPending ? "Connexion…" : "Connecter"}
              </Button>
            </DialogFooter>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
