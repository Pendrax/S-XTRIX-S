// Threat alert helpers: short WebAudio alarm (no asset) + mute preference.
let _ctx = null;

export function isMuted() {
  return localStorage.getItem("threatAlertsMuted") === "1";
}

export function setMuted(m) {
  localStorage.setItem("threatAlertsMuted", m ? "1" : "0");
}

export function playThreatAlert() {
  if (isMuted()) return;
  _tones([[0, 880], [0.22, 1175]]);
}

// Insistent alarm for a real downgrade to A5/0 (IMSI-catcher signature).
export function playDowngradeAlert() {
  if (isMuted()) return;
  _tones([[0, 1175], [0.18, 1568], [0.36, 1175], [0.54, 1568]], 0.2);
}

function _tones(seq, vol = 0.16) {
  try {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return;
    _ctx = _ctx || new AC();
    const ctx = _ctx;
    if (ctx.state === "suspended") ctx.resume();
    const now = ctx.currentTime;
    seq.forEach(([t, freq]) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "square";
      osc.frequency.value = freq;
      gain.gain.setValueAtTime(0.0001, now + t);
      gain.gain.exponentialRampToValueAtTime(vol, now + t + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + t + 0.16);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now + t);
      osc.stop(now + t + 0.18);
    });
  } catch (e) { console.debug("threat alert sound unavailable:", e); }
}
