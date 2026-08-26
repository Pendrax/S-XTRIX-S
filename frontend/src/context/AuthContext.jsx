import React, { createContext, useContext, useState, useEffect } from "react";
import { api, getToken, setToken } from "@/lib/api";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  // null = checking session, false = anonymous, object = authenticated user
  const [user, setUser] = useState(null);

  useEffect(() => {
    if (!getToken()) { setUser(false); return; }
    api.me().then(setUser).catch(() => { setToken(null); setUser(false); });
  }, []);

  const login = async (email, password) => {
    const { token, user: u } = await api.login(email, password);
    setToken(token);
    setUser(u);
    return u;
  };

  const logout = async () => {
    try { await api.logout(); } catch (e) { /* token may be expired */ }
    setToken(null);
    setUser(false);
    window.location.assign("/login");
  };

  const isAdmin = !!user && user.role === "admin";
  const canWrite = !!user && (user.role === "admin" || user.role === "operator");

  return (
    <AuthContext.Provider value={{ user, setUser, login, logout, isAdmin, canWrite }}>
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => useContext(AuthContext);
