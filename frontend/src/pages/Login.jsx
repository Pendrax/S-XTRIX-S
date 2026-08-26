import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "@/context/AuthContext";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Broadcast, ShieldCheck, SignIn } from "@phosphor-icons/react";
import { APP_VERSION } from "@/lib/version";

function formatDetail(detail) {
  if (detail == null) return "Connexion impossible. Réessayez.";
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((e) => e?.msg || JSON.stringify(e)).join(" ");
  return String(detail);
}

export default function Login() {
  const { login } = useAuth();
  const nav = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await login(email.trim(), password);
      nav("/live", { replace: true });
    } catch (err) {
      setError(formatDetail(err?.response?.data?.detail) || err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen w-screen flex items-center justify-center bg-background text-foreground grain px-4" data-testid="login-page">
      <div className="w-full max-w-sm">
        <div className="flex items-center gap-3 mb-8">
          <div className="w-11 h-11 flex items-center justify-center border border-border rounded-sm bg-surface-elevated">
            <Broadcast size={24} weight="duotone" className="text-primary" />
          </div>
          <div>
            <h1 className="text-lg font-semibold tracking-tight">S XTRIX S PASSIF</h1>
            <p className="text-[11px] text-muted-foreground mono">Surveillance passive · accès restreint</p>
          </div>
        </div>

        <form onSubmit={submit} className="border border-border rounded-md bg-surface p-6 space-y-4">
          <div className="flex items-center gap-2 text-[11px] text-signal-active mono">
            <ShieldCheck size={14} /> Authentification requise
          </div>
          <div>
            <label className="text-[10px] uppercase tracking-wider text-muted-foreground">Identifiant (email)</label>
            <Input data-testid="login-email" type="email" value={email} autoFocus autoComplete="username"
              onChange={(e) => setEmail(e.target.value)} placeholder="admin@sxtrix.local"
              className="h-9 rounded-sm text-sm mono mt-1" />
          </div>
          <div>
            <label className="text-[10px] uppercase tracking-wider text-muted-foreground">Mot de passe</label>
            <Input data-testid="login-password" type="password" value={password} autoComplete="current-password"
              onChange={(e) => setPassword(e.target.value)} placeholder="••••••••"
              className="h-9 rounded-sm text-sm mono mt-1" />
          </div>
          {error && <div data-testid="login-error" className="text-[11px] text-signal-alert border border-signal-alert/40 bg-signal-alert/10 rounded-sm px-2 py-1.5">{error}</div>}
          <Button data-testid="login-submit" type="submit" disabled={busy || !email || !password}
            className="w-full h-9 gap-2 rounded-sm">
            <SignIn size={16} /> {busy ? "Connexion…" : "Se connecter"}
          </Button>
        </form>
        <p className="text-center text-[10px] text-muted-foreground mono mt-4">v{APP_VERSION} · usage autorisé uniquement</p>
      </div>
    </div>
  );
}
