import React, { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { ScrollArea } from "@/components/ui/scroll-area";
import { UserPlus, Trash, ShieldStar, UserGear, Eye } from "@phosphor-icons/react";
import { toast } from "sonner";

const ROLE_META = {
  admin: { label: "Administrateur", icon: ShieldStar, color: "#EF4444" },
  operator: { label: "Opérateur", icon: UserGear, color: "#F59E0B" },
  viewer: { label: "Observateur", icon: Eye, color: "#71717A" },
};

function RoleBadge({ role }) {
  const m = ROLE_META[role] || ROLE_META.viewer;
  const Icon = m.icon;
  return (
    <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-sm text-[10px] mono border"
      style={{ color: m.color, borderColor: m.color + "66" }}>
      <Icon size={11} /> {m.label}
    </span>
  );
}

export default function Users() {
  const { user: me } = useAuth();
  const qc = useQueryClient();
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState("viewer");

  const { data: users = [] } = useQuery({ queryKey: ["users"], queryFn: api.listUsers, refetchInterval: 8000 });

  const createM = useMutation({
    mutationFn: () => api.createUser({ email, name, password, role }),
    onSuccess: () => { toast.success("Utilisateur créé"); setEmail(""); setName(""); setPassword(""); setRole("viewer"); qc.invalidateQueries({ queryKey: ["users"] }); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Création impossible"),
  });
  const roleM = useMutation({
    mutationFn: ({ id, role }) => api.updateUser(id, { role }),
    onSuccess: () => { toast.success("Rôle mis à jour"); qc.invalidateQueries({ queryKey: ["users"] }); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Modification impossible"),
  });
  const delM = useMutation({
    mutationFn: (id) => api.deleteUser(id),
    onSuccess: (r) => { toast.info(`${r.deleted} supprimé`); qc.invalidateQueries({ queryKey: ["users"] }); },
    onError: (e) => toast.error(e?.response?.data?.detail || "Suppression impossible"),
  });

  return (
    <div className="flex flex-col h-full min-h-0" data-testid="users-page">
      <div className="px-4 py-2.5 border-b border-border flex items-center gap-2">
        <UserGear size={16} className="text-primary" />
        <span className="text-sm font-semibold">Gestion des utilisateurs</span>
        <span className="mono text-[11px] text-muted-foreground ml-2">{users.length} compte(s)</span>
      </div>
      <ScrollArea className="flex-1">
        <div className="p-4 space-y-4 max-w-4xl">
          {/* Create */}
          <div className="border border-border rounded-sm p-3 space-y-3" data-testid="user-create">
            <div className="flex items-center gap-1.5 text-[10px] uppercase tracking-wider text-muted-foreground">
              <UserPlus size={13} /> Nouveau compte
            </div>
            <div className="flex flex-wrap items-end gap-3">
              <div className="flex-1 min-w-[180px]">
                <label className="text-[10px] uppercase tracking-wider text-muted-foreground">Email</label>
                <Input data-testid="user-email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="agent@sxtrix.local" className="h-8 rounded-sm text-xs mono mt-1" />
              </div>
              <div className="w-40">
                <label className="text-[10px] uppercase tracking-wider text-muted-foreground">Nom</label>
                <Input data-testid="user-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="optionnel" className="h-8 rounded-sm text-xs mt-1" />
              </div>
              <div className="w-44">
                <label className="text-[10px] uppercase tracking-wider text-muted-foreground">Mot de passe</label>
                <Input data-testid="user-password" type="text" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="≥ 8 caractères" className="h-8 rounded-sm text-xs mono mt-1" />
              </div>
              <div className="w-40">
                <label className="text-[10px] uppercase tracking-wider text-muted-foreground">Rôle</label>
                <Select value={role} onValueChange={setRole}>
                  <SelectTrigger className="h-8 rounded-sm text-xs mt-1" data-testid="user-role"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="admin">Administrateur</SelectItem>
                    <SelectItem value="operator">Opérateur</SelectItem>
                    <SelectItem value="viewer">Observateur</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <Button data-testid="user-create-btn" size="sm" onClick={() => createM.mutate()}
                disabled={createM.isPending || !email || password.length < 8}
                className="h-8 gap-1.5 rounded-sm"><UserPlus size={14} /> Créer</Button>
            </div>
            <p className="text-[10px] text-muted-foreground">Observateur = lecture seule · Opérateur = scans/captures · Administrateur = tout + gestion des comptes.</p>
          </div>

          {/* List */}
          <div className="space-y-1.5" data-testid="user-list">
            {users.map((u) => (
              <div key={u.id} data-testid={`user-${u.id}`} className="border border-border rounded-sm px-3 py-2 flex items-center gap-3 flex-wrap bg-surface">
                <span className="text-xs font-semibold">{u.name || u.email.split("@")[0]}</span>
                <span className="mono text-[11px] text-muted-foreground">{u.email}</span>
                {u.id === me?.id && <span className="text-[9px] mono text-signal-active">(vous)</span>}
                <div className="ml-auto flex items-center gap-2">
                  <RoleBadge role={u.role} />
                  <Select value={u.role} onValueChange={(v) => roleM.mutate({ id: u.id, role: v })} disabled={u.id === me?.id}>
                    <SelectTrigger className="h-7 w-32 rounded-sm text-[11px]" data-testid={`user-role-${u.id}`}><SelectValue /></SelectTrigger>
                    <SelectContent>
                      <SelectItem value="admin">Administrateur</SelectItem>
                      <SelectItem value="operator">Opérateur</SelectItem>
                      <SelectItem value="viewer">Observateur</SelectItem>
                    </SelectContent>
                  </Select>
                  <button data-testid={`user-del-${u.id}`} title="Supprimer" disabled={u.id === me?.id}
                    onClick={() => delM.mutate(u.id)}
                    className="text-muted-foreground hover:text-signal-alert disabled:opacity-30"><Trash size={14} /></button>
                </div>
              </div>
            ))}
          </div>
        </div>
      </ScrollArea>
    </div>
  );
}
