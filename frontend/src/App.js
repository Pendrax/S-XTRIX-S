import "@/App.css";
import { BrowserRouter, Routes, Route, Navigate, useLocation } from "react-router-dom";
import { motion } from "framer-motion";
import { SessionProvider } from "@/context/SessionContext";
import { Sidebar } from "@/components/Sidebar";
import { TopBar } from "@/components/TopBar";
import { Toaster } from "@/components/ui/sonner";
import { ThreatAlerts } from "@/components/ThreatAlerts";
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
import Paging from "@/pages/Paging";
import MultiRx from "@/pages/MultiRx";
import Tetra from "@/pages/Tetra";
import ImsiCatcher from "@/pages/ImsiCatcher";
import RfDetector from "@/pages/RfDetector";
import Station from "@/pages/Station";
import AiAssistant from "@/pages/AiAssistant";
import Kraken from "@/pages/Kraken";
import SigintMap from "@/pages/SigintMap";
import GopherTrunk from "@/pages/GopherTrunk";
import TmsiTools from "@/pages/TmsiTools";
import Surveillance from "@/pages/Surveillance";
import ThreatsLive from "@/pages/ThreatsLive";
import BtsGuardian from "@/pages/BtsGuardian";
import Tracker from "@/pages/Tracker";
import Adsb from "@/pages/Adsb";
import Ais from "@/pages/Ais";
import SpectrumSurvey from "@/pages/SpectrumSurvey";
import Gnss from "@/pages/Gnss";

const TITLES = { "/live": "Live Scan", "/tracker": "Suivi tactique unifié", "/spectrum": "Spectre / Fréquences", "/map": "Map & Cells", "/threats-live": "Menaces temps réel", "/guardian": "BTS Guardian", "/threats": "Détecteur Rogue BTS", "/correlations": "Corrélations / Menaces persistantes", "/timeline": "Rejeu temporel", "/community": "Base communautaire", "/cipher": "Historique du chiffrement", "/paging": "Détecteur de paging", "/multirx": "Multi-Récepteur", "/tetra": "Décodeur TETRA", "/imsi": "IMSI Catcher", "/rf": "Détecteur RF (toute fréquence)", "/station": "Station 24/7", "/ai": "Assistant IA", "/kraken": "Radiogoniométrie KrakenSDR", "/sigint": "SIGINT / RF Map", "/gophertrunk": "GopherTrunk — Radio numérique trunked", "/tmsi": "TMSI / Identités", "/surveillance": "Contre-surveillance (TSCM)", "/decode": "Décodage GSM", "/decoder": "Décodeur de fichiers (grgsm_decode)", "/capture": "Capture Wireshark", "/integrity": "Crypto & Intégrité", "/replay": "Session Replay", "/adsb": "ADS-B Aviation", "/ais": "AIS Maritime", "/survey": "Survey spectre large bande", "/gnss": "Brouillage / spoofing GNSS" };

function Shell({ title, children }) {
  const location = useLocation();
  return (
    <div className="flex h-screen w-screen overflow-hidden bg-background text-foreground grain">
      <Sidebar />
      <div className="flex flex-col flex-1 min-w-0">
        <TopBar title={title} />
        <main className="flex-1 min-h-0 overflow-hidden relative">
          <motion.div
            key={location.pathname}
            className="h-full w-full"
            initial={{ opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.15, ease: "easeOut" }}
          >
            {children}
          </motion.div>
        </main>
      </div>
    </div>
  );
}

function App() {
  return (
    <div className="App">
      <SessionProvider>
        <BrowserRouter>
          <ThreatAlerts />
          <Routes>
            <Route path="/" element={<Navigate to="/live" replace />} />
            <Route path="/live" element={<Shell title={TITLES["/live"]}><LiveScan /></Shell>} />
            <Route path="/spectrum" element={<Shell title={TITLES["/spectrum"]}><Spectrum /></Shell>} />
            <Route path="/map" element={<Shell title={TITLES["/map"]}><MapCells /></Shell>} />
            <Route path="/threats-live" element={<Shell title={TITLES["/threats-live"]}><ThreatsLive /></Shell>} />
            <Route path="/tracker" element={<Shell title={TITLES["/tracker"]}><Tracker /></Shell>} />
            <Route path="/guardian" element={<Shell title={TITLES["/guardian"]}><BtsGuardian /></Shell>} />
            <Route path="/threats" element={<Shell title={TITLES["/threats"]}><Threats /></Shell>} />
            <Route path="/correlations" element={<Shell title={TITLES["/correlations"]}><Correlations /></Shell>} />
            <Route path="/timeline" element={<Shell title={TITLES["/timeline"]}><TimeReplay /></Shell>} />
            <Route path="/community" element={<Shell title={TITLES["/community"]}><Community /></Shell>} />
            <Route path="/cipher" element={<Shell title={TITLES["/cipher"]}><CipherHistory /></Shell>} />
            <Route path="/paging" element={<Shell title={TITLES["/paging"]}><Paging /></Shell>} />
            <Route path="/multirx" element={<Shell title={TITLES["/multirx"]}><MultiRx /></Shell>} />
            <Route path="/tetra" element={<Shell title={TITLES["/tetra"]}><Tetra /></Shell>} />
            <Route path="/imsi" element={<Shell title={TITLES["/imsi"]}><ImsiCatcher /></Shell>} />
            <Route path="/rf" element={<Shell title={TITLES["/rf"]}><RfDetector /></Shell>} />
            <Route path="/station" element={<Shell title={TITLES["/station"]}><Station /></Shell>} />
            <Route path="/ai" element={<Shell title={TITLES["/ai"]}><AiAssistant /></Shell>} />
            <Route path="/kraken" element={<Shell title={TITLES["/kraken"]}><Kraken /></Shell>} />
            <Route path="/sigint" element={<Shell title={TITLES["/sigint"]}><SigintMap /></Shell>} />
            <Route path="/gophertrunk" element={<Shell title={TITLES["/gophertrunk"]}><GopherTrunk /></Shell>} />
            <Route path="/tmsi" element={<Shell title={TITLES["/tmsi"]}><TmsiTools /></Shell>} />
            <Route path="/surveillance" element={<Shell title={TITLES["/surveillance"]}><Surveillance /></Shell>} />
            <Route path="/decode" element={<Shell title={TITLES["/decode"]}><Decoder /></Shell>} />
            <Route path="/decoder" element={<Shell title={TITLES["/decoder"]}><FileDecoder /></Shell>} />
            <Route path="/adsb" element={<Shell title={TITLES["/adsb"]}><Adsb /></Shell>} />
            <Route path="/ais" element={<Shell title={TITLES["/ais"]}><Ais /></Shell>} />
            <Route path="/survey" element={<Shell title={TITLES["/survey"]}><SpectrumSurvey /></Shell>} />
            <Route path="/gnss" element={<Shell title={TITLES["/gnss"]}><Gnss /></Shell>} />
            <Route path="/capture" element={<Shell title={TITLES["/capture"]}><Capture /></Shell>} />
            <Route path="/integrity" element={<Shell title={TITLES["/integrity"]}><Integrity /></Shell>} />
            <Route path="/replay" element={<Shell title={TITLES["/replay"]}><SessionReplay /></Shell>} />
            <Route path="*" element={<Navigate to="/live" replace />} />
          </Routes>
        </BrowserRouter>
        <Toaster position="top-right" theme="dark" />
      </SessionProvider>
    </div>
  );
}

export default App;
