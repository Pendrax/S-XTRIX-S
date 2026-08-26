import "@/App.css";
import { BrowserRouter, Routes, Route, Navigate, Outlet } from "react-router-dom";
import { AuthProvider, useAuth } from "@/context/AuthContext";
import { SessionProvider } from "@/context/SessionContext";
import { Sidebar } from "@/components/Sidebar";
import { TopBar } from "@/components/TopBar";
import { Toaster } from "@/components/ui/sonner";
import { ThreatAlerts } from "@/components/ThreatAlerts";
import Login from "@/pages/Login";
import LiveScan from "@/pages/LiveScan";
import MapCells from "@/pages/MapCells";
import SessionReplay from "@/pages/SessionReplay";
import Decoder from "@/pages/Decoder";
import FileDecoder from "@/pages/FileDecoder";
import Capture from "@/pages/Capture";
import Spectrum from "@/pages/Spectrum";
import Integrity from "@/pages/Integrity";
import Threats from "@/pages/Threats";
import Correlations from "@/pages/Correlations";
import TimeReplay from "@/pages/TimeReplay";
import Community from "@/pages/Community";
import CipherHistory from "@/pages/CipherHistory";
import Users from "@/pages/Users";
import Audit from "@/pages/Audit";

const TITLES = { "/live": "Live Scan", "/spectrum": "Spectre / Fréquences", "/map": "Map & Cells", "/threats": "Détecteur Rogue BTS", "/correlations": "Corrélations / Menaces persistantes", "/timeline": "Rejeu temporel", "/community": "Base communautaire", "/cipher": "Historique du chiffrement", "/decode": "Décodage GSM", "/decoder": "Décodeur de fichiers (grgsm_decode)", "/capture": "Capture Wireshark", "/integrity": "Crypto & Intégrité", "/replay": "Session Replay", "/users": "Utilisateurs", "/audit": "Journal d'audit" };

function Shell({ title, children }) {
  return (
    <div className="flex h-screen w-screen overflow-hidden bg-background text-foreground grain">
      <Sidebar />
      <div className="flex flex-col flex-1 min-w-0">
        <TopBar title={title} />
        <main className="flex-1 min-h-0 overflow-hidden relative">{children}</main>
      </div>
    </div>
  );
}

function AdminRoute({ children }) {
  const { isAdmin } = useAuth();
  return isAdmin ? children : <Navigate to="/live" replace />;
}

function ProtectedLayout() {
  const { user } = useAuth();
  if (user === null) {
    return (
      <div className="h-screen w-screen flex items-center justify-center bg-background text-muted-foreground text-sm grain">
        Chargement…
      </div>
    );
  }
  if (!user) return <Navigate to="/login" replace />;
  return (
    <SessionProvider>
      <ThreatAlerts />
      <Outlet />
    </SessionProvider>
  );
}

function App() {
  return (
    <div className="App">
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/login" element={<Login />} />
            <Route element={<ProtectedLayout />}>
              <Route path="/" element={<Navigate to="/live" replace />} />
              <Route path="/live" element={<Shell title={TITLES["/live"]}><LiveScan /></Shell>} />
              <Route path="/spectrum" element={<Shell title={TITLES["/spectrum"]}><Spectrum /></Shell>} />
              <Route path="/map" element={<Shell title={TITLES["/map"]}><MapCells /></Shell>} />
              <Route path="/threats" element={<Shell title={TITLES["/threats"]}><Threats /></Shell>} />
              <Route path="/correlations" element={<Shell title={TITLES["/correlations"]}><Correlations /></Shell>} />
              <Route path="/timeline" element={<Shell title={TITLES["/timeline"]}><TimeReplay /></Shell>} />
              <Route path="/community" element={<Shell title={TITLES["/community"]}><Community /></Shell>} />
              <Route path="/cipher" element={<Shell title={TITLES["/cipher"]}><CipherHistory /></Shell>} />
              <Route path="/decode" element={<Shell title={TITLES["/decode"]}><Decoder /></Shell>} />
              <Route path="/decoder" element={<Shell title={TITLES["/decoder"]}><FileDecoder /></Shell>} />
              <Route path="/capture" element={<Shell title={TITLES["/capture"]}><Capture /></Shell>} />
              <Route path="/integrity" element={<Shell title={TITLES["/integrity"]}><Integrity /></Shell>} />
              <Route path="/replay" element={<Shell title={TITLES["/replay"]}><SessionReplay /></Shell>} />
              <Route path="/users" element={<Shell title={TITLES["/users"]}><AdminRoute><Users /></AdminRoute></Shell>} />
              <Route path="/audit" element={<Shell title={TITLES["/audit"]}><AdminRoute><Audit /></AdminRoute></Shell>} />
              <Route path="*" element={<Navigate to="/live" replace />} />
            </Route>
          </Routes>
        </BrowserRouter>
        <Toaster position="top-right" theme="dark" />
      </AuthProvider>
    </div>
  );
}

export default App;
