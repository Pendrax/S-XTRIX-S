import "@/App.css";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { SessionProvider } from "@/context/SessionContext";
import { Sidebar } from "@/components/Sidebar";
import { TopBar } from "@/components/TopBar";
import { Toaster } from "@/components/ui/sonner";
import LiveScan from "@/pages/LiveScan";
import MapCells from "@/pages/MapCells";
import SessionReplay from "@/pages/SessionReplay";
import Decoder from "@/pages/Decoder";
import Capture from "@/pages/Capture";

const TITLES = { "/live": "Live Scan", "/map": "Map & Cells", "/decode": "Décodage GSM", "/capture": "Capture Wireshark", "/replay": "Session Replay" };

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

function App() {
  return (
    <div className="App">
      <SessionProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/" element={<Navigate to="/live" replace />} />
            <Route path="/live" element={<Shell title={TITLES["/live"]}><LiveScan /></Shell>} />
            <Route path="/map" element={<Shell title={TITLES["/map"]}><MapCells /></Shell>} />
            <Route path="/decode" element={<Shell title={TITLES["/decode"]}><Decoder /></Shell>} />
            <Route path="/capture" element={<Shell title={TITLES["/capture"]}><Capture /></Shell>} />
            <Route path="/replay" element={<Shell title={TITLES["/replay"]}><SessionReplay /></Shell>} />
          </Routes>
        </BrowserRouter>
        <Toaster position="top-right" theme="dark" />
      </SessionProvider>
    </div>
  );
}

export default App;
