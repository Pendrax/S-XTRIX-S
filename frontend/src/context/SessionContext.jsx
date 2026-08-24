import React, { createContext, useContext, useState, useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";

const SessionContext = createContext(null);

export function SessionProvider({ children }) {
  const [activeId, setActiveId] = useState(() => localStorage.getItem("activeSession") || null);

  const { data: sessions = [], refetch } = useQuery({
    queryKey: ["sessions"],
    queryFn: api.listSessions,
    refetchInterval: 4000,
  });

  useEffect(() => {
    if (activeId) localStorage.setItem("activeSession", activeId);
  }, [activeId]);

  useEffect(() => {
    if (!activeId && sessions.length) setActiveId(sessions[0].id);
    if (activeId && sessions.length && !sessions.find((s) => s.id === activeId)) {
      setActiveId(sessions[0]?.id || null);
    }
  }, [sessions, activeId]);

  const active = sessions.find((s) => s.id === activeId) || null;

  return (
    <SessionContext.Provider value={{ sessions, activeId, setActiveId, active, refetchSessions: refetch }}>
      {children}
    </SessionContext.Provider>
  );
}

export const useSession = () => useContext(SessionContext);
