import axios from "axios";

const BACKEND_URL = process.env.REACT_APP_BACKEND_URL;
export const API = `${BACKEND_URL}/api`;

const client = axios.create({ baseURL: API });

export const api = {
  version: () => client.get("/version").then((r) => r.data),
  hardware: () => client.get("/hardware").then((r) => r.data),

  listSessions: () => client.get("/sessions").then((r) => r.data),
  createSession: (payload) => client.post("/sessions", payload).then((r) => r.data),
  getSession: (id) => client.get(`/sessions/${id}`).then((r) => r.data),
  deleteSession: (id) => client.delete(`/sessions/${id}`).then((r) => r.data),
  startSession: (id) => client.post(`/sessions/${id}/start`).then((r) => r.data),
  stopSession: (id) => client.post(`/sessions/${id}/stop`).then((r) => r.data),
  summary: (id) => client.get(`/sessions/${id}/summary`).then((r) => r.data),

  addPoint: (payload) => client.post("/points", payload).then((r) => r.data),
  getPoints: (id) => client.get(`/sessions/${id}/points`).then((r) => r.data),

  observations: (id, limit = 200) =>
    client.get(`/sessions/${id}/observations`, { params: { limit } }).then((r) => r.data),

  cells: (params = {}) => client.get("/cells", { params }).then((r) => r.data),
  cell: (key) => client.get(`/cells/${key}`).then((r) => r.data),
  cellPower: (key) => client.get(`/cells/${key}/power`).then((r) => r.data),
  cellTranscript: (key) => client.get(`/cells/${key}/transcript`).then((r) => r.data),

  decodeGsmtap: (hex) => client.post("/decode/gsmtap", { hex }).then((r) => r.data),
  sessionTranscript: (id, limit = 150) =>
    client.get(`/sessions/${id}/transcript`, { params: { limit } }).then((r) => r.data),
  transcriptDownloadUrl: (id) => `${API}/sessions/${id}/export/transcript`,

  events: (params = {}) => client.get("/events", { params }).then((r) => r.data),

  importFile: (id, formData) =>
    client.post(`/sessions/${id}/import`, formData, {
      headers: { "Content-Type": "multipart/form-data" },
    }).then((r) => r.data),

  exportPcap: (id) => client.post(`/sessions/${id}/export/pcap`).then((r) => r.data),
  artifacts: (id) => client.get(`/sessions/${id}/artifacts`).then((r) => r.data),
  downloadUrl: (artifactId) => `${API}/artifacts/${artifactId}/download`,
  downloadReport: async (sessionId, format = "pdf") => {
    const res = await client.get(`/sessions/${sessionId}/report`, { params: { format }, responseType: "blob" });
    const cd = res.headers["content-disposition"] || "";
    const m = cd.match(/filename="?([^"]+)"?/);
    const filename = m ? m[1] : `rapport_sxtrix.${format === "csv" ? "csv" : "pdf"}`;
    const url = URL.createObjectURL(res.data);
    const a = document.createElement("a");
    a.href = url; a.download = filename;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 4000);
    return { sha: res.headers["x-report-sha256"], sig: res.headers["x-report-signature"], filename };
  },

  gpsLive: () => client.get("/gps/live").then((r) => r.data),
  captureTools: () => client.get("/capture/tools").then((r) => r.data),
  livemonStart: (id, body) => client.post(`/sessions/${id}/livemon/start`, body).then((r) => r.data),
  livemonStop: (id) => client.post(`/sessions/${id}/livemon/stop`).then((r) => r.data),
  livemonStatus: (id) => client.get(`/sessions/${id}/livemon/status`).then((r) => r.data),

  compare: (a, b) => client.get("/compare", { params: { session_a: a, session_b: b } }).then((r) => r.data),

  spectrum: (id) => client.get(`/sessions/${id}/spectrum`).then((r) => r.data),
  sessionThreats: (id) => client.get(`/sessions/${id}/threats`).then((r) => r.data),

  cryptoHash: (data) => client.post("/crypto/hash", { data }).then((r) => r.data),
  cryptoIdentify: (value) => client.post("/crypto/identify", { value }).then((r) => r.data),
  cryptoVerify: (artifact_id, expected) => client.post("/crypto/verify", { artifact_id, expected }).then((r) => r.data),
  sessionIntegrity: (id) => client.get(`/sessions/${id}/integrity`).then((r) => r.data),

  clearObservations: (id) => client.delete(`/sessions/${id}/observations`).then((r) => r.data),

  campaignCorrelation: () => client.get("/correlations/campaign").then((r) => r.data),

  threatConfig: () => client.get("/threat/config").then((r) => r.data),
  saveThreatConfig: (body) => client.post("/threat/config", body).then((r) => r.data),
  resetThreatConfig: () => client.post("/threat/config/reset").then((r) => r.data),

  sessionTimeline: (id) => client.get(`/sessions/${id}/timeline`).then((r) => r.data),
  timelineAll: () => client.get("/timeline").then((r) => r.data),

  communityMap: () => client.get("/community/map").then((r) => r.data),

  radioDiagnostics: () => client.get("/diagnostics/radio", { timeout: 120000 }).then((r) => r.data),
  scanDiag: (id) => client.get(`/sessions/${id}/scan/diag`).then((r) => r.data),
  captureIngest: (session_id, enabled) =>
    client.post("/capture/ingest", { session_id, enabled }).then((r) => r.data),
  captureSi: () => client.get("/capture/si").then((r) => r.data),
  captureAlerts: () => client.get("/capture/alerts").then((r) => r.data),
  sdcchStart: (id, payload) => client.post(`/sessions/${id}/sdcch/start`, payload).then((r) => r.data),
  sdcchStop: (id) => client.post(`/sessions/${id}/sdcch/stop`).then((r) => r.data),
  sdcchStatus: (id) => client.get(`/sessions/${id}/sdcch/status`).then((r) => r.data),

  sweepStart: (id, payload) => client.post(`/sessions/${id}/sweep/start`, payload).then((r) => r.data),
  sweepStop: (id) => client.post(`/sessions/${id}/sweep/stop`).then((r) => r.data),
  sweepStatus: (id) => client.get(`/sessions/${id}/sweep/status`).then((r) => r.data),

  decodeTools: () => client.get("/decode/tools").then((r) => r.data),
  decodeFiles: () => client.get("/decode/files").then((r) => r.data),
  decodeUploadChunk: (form) => client.post("/decode/upload/chunk", form).then((r) => r.data),
  decodeDeleteFile: (name) => client.delete(`/decode/files/${encodeURIComponent(name)}`).then((r) => r.data),
  decodeFileStart: (id, payload) => client.post(`/sessions/${id}/decode/start`, payload).then((r) => r.data),
  decodeFileStop: (id) => client.post(`/sessions/${id}/decode/stop`).then((r) => r.data),
  decodeFileStatus: (id) => client.get(`/sessions/${id}/decode/status`).then((r) => r.data),
  captureStart: (payload) => client.post("/decode/capture/start", payload).then((r) => r.data),
  captureStop: () => client.post("/decode/capture/stop").then((r) => r.data),
  captureStatus: () => client.get("/decode/capture/status").then((r) => r.data),
  cipherTimeline: (sessionId) => client.get("/cipher/timeline", { params: sessionId ? { session_id: sessionId } : {} }).then((r) => r.data),
  cipherClear: (sessionId) => client.delete("/cipher/timeline", { params: sessionId ? { session_id: sessionId } : {} }).then((r) => r.data),
  paging: () => client.get("/paging").then((r) => r.data),
  pagingThreshold: (value) => client.post("/paging/threshold", { value }).then((r) => r.data),
  pagingClear: () => client.delete("/paging").then((r) => r.data),
  multirxStatus: () => client.get("/multirx/status").then((r) => r.data),
  multirxStart: (payload) => client.post("/multirx/start", payload).then((r) => r.data),
  multirxStop: () => client.post("/multirx/stop").then((r) => r.data),
  tetraStatus: () => client.get("/tetra/status").then((r) => r.data),
  tetraStart: (payload) => client.post("/tetra/start", payload).then((r) => r.data),
  tetraStop: () => client.post("/tetra/stop").then((r) => r.data),
  tetraVoices: () => client.get("/tetra/voices").then((r) => r.data),
  tetraVoiceUrl: (name) => `${API}/tetra/voice/${encodeURIComponent(name)}`,
  imsiList: () => client.get("/imsi").then((r) => r.data),
  imsiClear: () => client.delete("/imsi").then((r) => r.data),
  rfStats: () => client.get("/rf/stats").then((r) => r.data),
  rfProtocols: (params) => client.get("/rf/protocols", { params }).then((r) => r.data),
  rfSweepStatus: () => client.get("/rf/sweep/status").then((r) => r.data),
  rfSweepStart: (payload) => client.post("/rf/sweep/start", payload).then((r) => r.data),
  rfSweepStop: () => client.post("/rf/sweep/stop").then((r) => r.data),
  rfRtl433: (payload) => client.post("/rf/rtl433", payload).then((r) => r.data),
  aiStatus: () => client.get("/ai/status").then((r) => r.data),
  aiConfig: (payload) => client.post("/ai/config", payload).then((r) => r.data),
  aiChat: (payload) => client.post("/ai/chat", payload).then((r) => r.data),
  aiAnalyze: (payload) => client.post("/ai/analyze", payload).then((r) => r.data),
  aiAction: (payload) => client.post("/ai/action", payload).then((r) => r.data),
  stationEvents: (limit = 200) => client.get("/station/events", { params: { limit } }).then((r) => r.data),
  krakenStatus: () => client.get("/kraken/status").then((r) => r.data),
  krakenConfig: (payload) => client.post("/kraken/config", payload).then((r) => r.data),
  krakenBearings: (limit = 300) => client.get("/kraken/bearings", { params: { limit } }).then((r) => r.data),
  krakenFix: () => client.get("/kraken/fix").then((r) => r.data),
  krakenClear: () => client.delete("/kraken/bearings").then((r) => r.data),
  stationStatus: () => client.get("/station/status").then((r) => r.data),
  stationConfig: (payload) => client.post("/station/config", payload).then((r) => r.data),
  stationTest: () => client.post("/station/test").then((r) => r.data),

  captureFrames: (since = 0) => client.get("/capture/frames", { params: { since } }).then((r) => r.data),
  clearCaptureFrames: () => client.post("/capture/frames/clear").then((r) => r.data),

  xtrixStatus: () => client.get("/xtrix/status").then((r) => r.data),
  xtrixConnect: (payload) => client.post("/xtrix/config", payload).then((r) => r.data),
  xtrixDisconnect: () => client.delete("/xtrix/config").then((r) => r.data),
  xtrixSync: (id) => client.post(`/sessions/${id}/xtrix/sync`).then((r) => r.data),
  xtrixAutosync: (payload) => client.post("/xtrix/autosync", payload).then((r) => r.data),
  xtrixAutosyncStatus: (id) => client.get("/xtrix/autosync", { params: { session_id: id } }).then((r) => r.data),
  xtrixRealtimeStatus: () => client.get("/xtrix/realtime").then((r) => r.data),
  xtrixRealtime: (payload) => client.post("/xtrix/realtime", payload).then((r) => r.data),

  threatsLive: () => client.get("/threats/live").then((r) => r.data),

  adsbStatus: () => client.get("/adsb/status").then((r) => r.data),
  adsbAircraft: () => client.get("/adsb/aircraft").then((r) => r.data),
  adsbStart: (body = {}) => client.post("/adsb/start", body).then((r) => r.data),
  adsbStop: () => client.post("/adsb/stop").then((r) => r.data),
  adsbIngest: (body) => client.post("/adsb/ingest", body).then((r) => r.data),
  adsbClear: () => client.delete("/adsb/aircraft").then((r) => r.data),

  aisStatus: () => client.get("/ais/status").then((r) => r.data),
  aisShips: () => client.get("/ais/ships").then((r) => r.data),
  aisStart: (body = {}) => client.post("/ais/start", body).then((r) => r.data),
  aisStop: () => client.post("/ais/stop").then((r) => r.data),
  aisIngest: (body) => client.post("/ais/ingest", body).then((r) => r.data),
  aisClear: () => client.delete("/ais/ships").then((r) => r.data),

  surveyStatus: () => client.get("/survey/status").then((r) => r.data),
  surveyData: () => client.get("/survey/data").then((r) => r.data),
  surveyStart: (body = {}) => client.post("/survey/start", body).then((r) => r.data),
  surveyStop: () => client.post("/survey/stop").then((r) => r.data),
  surveyIngest: (body) => client.post("/survey/ingest", body).then((r) => r.data),

  gnssStatus: () => client.get("/gnss/status").then((r) => r.data),
  gnssData: () => client.get("/gnss/data").then((r) => r.data),
  gnssStart: (body = {}) => client.post("/gnss/start", body).then((r) => r.data),
  gnssStop: () => client.post("/gnss/stop").then((r) => r.data),
  gnssIngest: (body) => client.post("/gnss/ingest", body).then((r) => r.data),

  guardianStatus: () => client.get("/guardian/status").then((r) => r.data),
  guardianTrusted: () => client.get("/guardian/trusted").then((r) => r.data),
  guardianTrust: (cell_key) => client.post("/guardian/trust", { cell_key }).then((r) => r.data),
  guardianUntrust: (cell_key) => client.delete(`/guardian/trusted/${cell_key}`).then((r) => r.data),
  guardianEvaluate: () => client.get("/guardian/evaluate").then((r) => r.data),
  guardianObserve: (body) => client.post("/guardian/observe", body).then((r) => r.data),

  sigintDetections: (params = {}) => client.get("/sigint/detections", { params }).then((r) => r.data),
  sigintPlugins: () => client.get("/sigint/plugins").then((r) => r.data),
  sigintScan: (payload) => client.post("/sigint/scan", payload).then((r) => r.data),
  sigintTriangulate: (payload) => client.post("/sigint/triangulate", payload).then((r) => r.data),
  sigintClear: () => client.delete("/sigint/detections").then((r) => r.data),

  gophertrunkStatus: () => client.get("/gophertrunk/status").then((r) => r.data),
  gophertrunkConfig: (payload) => client.post("/gophertrunk/config", payload).then((r) => r.data),
  gophertrunkStart: () => client.post("/gophertrunk/start").then((r) => r.data),
  gophertrunkStop: () => client.post("/gophertrunk/stop").then((r) => r.data),
  gophertrunkCalls: (limit = 100) => client.get("/gophertrunk/calls", { params: { limit } }).then((r) => r.data),
  gophertrunkSystems: () => client.get("/gophertrunk/systems").then((r) => r.data),
  gophertrunkTalkgroups: () => client.get("/gophertrunk/talkgroups").then((r) => r.data),
  gophertrunkAudioUrl: (id) => `${API}/gophertrunk/calls/${encodeURIComponent(id)}/audio`,

  sdrBackends: () => client.get("/sdr/backends").then((r) => r.data),

  tmsiDecode: (payload) => client.post("/tmsi/decode", payload).then((r) => r.data),
  tmsiEncode: (payload) => client.post("/tmsi/encode", payload).then((r) => r.data),
  tmsiMapStatus: () => client.get("/tmsi/map/status").then((r) => r.data),
  tmsiMapLive: (limit = 120) => client.get("/tmsi/map/live", { params: { limit } }).then((r) => r.data),
  tmsiMapSetTarget: (tmsi) => client.post("/tmsi/map/target", { tmsi }).then((r) => r.data),
  tmsiMapClearTarget: () => client.delete("/tmsi/map/target").then((r) => r.data),
  tmsiMapConfig: (payload) => client.post("/tmsi/map/config", payload).then((r) => r.data),
  tmsiMapStart: (note) => client.post("/tmsi/map/round/start", { note }).then((r) => r.data),
  tmsiMapStop: () => client.post("/tmsi/map/round/stop").then((r) => r.data),
  tmsiMapObserve: (tmsi) => client.post("/tmsi/map/observe", { tmsi }).then((r) => r.data),
  tmsiMapReset: () => client.post("/tmsi/map/reset").then((r) => r.data),

  surveillanceStatus: () => client.get("/surveillance/status").then((r) => r.data),
  surveillanceConfig: (payload) => client.post("/surveillance/config", payload).then((r) => r.data),
  surveillanceDetections: (params = {}) => client.get("/surveillance/detections", { params }).then((r) => r.data),
  surveillanceStart: () => client.post("/surveillance/start").then((r) => r.data),
  surveillanceStop: () => client.post("/surveillance/stop").then((r) => r.data),
  surveillanceIngest: (payload) => client.post("/surveillance/ingest", payload).then((r) => r.data),
  surveillanceClear: () => client.delete("/surveillance/detections").then((r) => r.data),

  gophertrunkTgLocations: () => client.get("/gophertrunk/tg-locations").then((r) => r.data),
  gophertrunkSetTgLocation: (payload) => client.post("/gophertrunk/tg-locations", payload).then((r) => r.data),
  gophertrunkDelTgLocation: (tg) => client.delete(`/gophertrunk/tg-locations/${encodeURIComponent(tg)}`).then((r) => r.data),

  trackerState: () => client.get("/tracker/state").then((r) => r.data),
  trackerAlerts: (limit = 50) => client.get("/tracker/alerts", { params: { limit } }).then((r) => r.data),
  trackerIngest: (body) => client.post("/tracker/ingest", body).then((r) => r.data),
  trackerConfig: (body) => client.post("/tracker/config", body).then((r) => r.data),
  trackerLock: (track_id, locked) => client.post("/tracker/lock", { track_id, locked }).then((r) => r.data),
  trackerZones: () => client.get("/tracker/zones").then((r) => r.data),
  trackerAddZone: (body) => client.post("/tracker/zones", body).then((r) => r.data),
  trackerDelZone: (zid) => client.delete(`/tracker/zones/${encodeURIComponent(zid)}`).then((r) => r.data),
  trackerAnalyze: (track_id) => client.post("/tracker/analyze", { track_id }).then((r) => r.data),
  trackerClear: () => client.delete("/tracker/tracks").then((r) => r.data),
  trackerHistory: (hours = 24) => client.get("/tracker/history", { params: { hours } }).then((r) => r.data),
  trackerHideHistory: () => client.delete("/tracker/history").then((r) => r.data),
};
