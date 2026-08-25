// GSM downlink channel grid (3GPP TS 45.005) — same constants as backend/gsm_decoder.py.
// Kept client-side so the ARFCN <-> MHz correspondence is instant while typing.
const GRIDS = [
  [0, 124, 935.0, 0, "P-GSM900"],
  [955, 1023, 935.0, 1024, "E/R-GSM900"],
  [128, 251, 869.2, 128, "GSM850"],
  [512, 885, 1805.2, 512, "DCS1800"],
];

export function arfcnToFreq(arfcn) {
  const a = Number(arfcn);
  if (!Number.isFinite(a)) return null;
  for (const [lo, hi, f0, base] of GRIDS) {
    if (a >= lo && a <= hi) return Number((f0 + 0.2 * (a - base)).toFixed(4));
  }
  return null;
}

export function arfcnBand(arfcn) {
  const a = Number(arfcn);
  if (a >= 1 && a <= 124) return "P-GSM900";
  if (a === 0 || (a >= 975 && a <= 1023)) return "E-GSM900";
  if (a >= 955 && a <= 974) return "R-GSM900";
  if (a >= 128 && a <= 251) return "GSM850";
  if (a >= 512 && a <= 885) return "DCS1800";
  return null;
}

// Nearest downlink channel for a hand-typed frequency, or null if off every grid.
export function freqToArfcn(mhz, tolKhz = 100) {
  const f = Number(mhz);
  if (!Number.isFinite(f)) return null;
  let best = null;
  for (const [lo, hi, f0, base] of GRIDS) {
    const n = Math.round((f - f0) / 0.2) + base;
    if (n < lo || n > hi) continue;
    const off = Math.abs(arfcnToFreq(n) - f) * 1000;
    if (off <= tolKhz && (!best || off < best.offsetKhz)) {
      best = { arfcn: n, freqMhz: arfcnToFreq(n), band: arfcnBand(n), offsetKhz: Number(off.toFixed(1)) };
    }
  }
  return best;
}
