// Finds when each mouth shape is said, using the words we already know and the sound of the clip.
// Each kind of sound leaves a rough fingerprint: how loud it is, and how hissy it is.
// We then pick the timing that fits the whole sentence best (the Viterbi method).
const FRAME = 0.01; // seconds
//              loudness in dB, spread, hiss in kHz, spread
const KINDS = {
  vowel: [-9, 7, 0.9, 0.6], soft: [-15, 7, 0.6, 0.5], hiss: [-20, 8, 5.0, 1.8], hush: [-18, 8, 3.4, 1.4],
  breath: [-27, 9, 2.0, 1.8], stop: [-29, 10, 1.2, 1.5], tap: [-20, 8, 0.9, 1.0], burst: [-25, 9, 3.2, 2.2], silence: [-46, 9, 1.5, 4],
};

function listen(sound) {
  const x = sound.getChannelData(0), n = Math.round(sound.sampleRate * FRAME), power = [], hiss = [];
  for (let i = 1; i + n <= x.length; i += n) {
    let a = 1e-10, b = 0;
    for (let k = i; k < i + n; k++) { a += x[k] * x[k]; b += (x[k] - x[k - 1]) ** 2; }
    power.push(a / n); hiss.push(sound.sampleRate / Math.PI * Math.asin(Math.min(1, Math.sqrt(b / a) / 2)) / 1000);
  }
  const top = [...power].sort((a, b) => b - a)[Math.floor(power.length * 0.03)];
  return { loud: power.map(p => Math.max(-55, Math.min(0, 10 * Math.log10(p / top)))), hiss };
}

// Fills in when each sound starts (`at`) and how long it lasts (`ms`).
export function timeSounds(parts, sound) {
  const { loud, hiss } = listen(sound), T = loud.length;
  const fit = Object.fromEntries(Object.entries(KINDS).map(([k, [l, ls, h, hs]]) => {
    const sums = new Float64Array(T + 1);
    for (let t = 0; t < T; t++) sums[t + 1] = sums[t] - 0.5 * (((loud[t] - l) / ls) ** 2 + ((hiss[t] - h) / hs) ** 2) - Math.log(ls * hs);
    return [k, sums];
  }));
  const speaking = loud.filter(l => l > -30).length, unit = speaking / parts.reduce((sum, p) => sum + p.size, 0);
  const quiet = fit.silence, N = parts.length;
  // best[i][t]: score when part i ends at frame t. rest[t]: the same, after an optional silence.
  let rest = new Float64Array(T + 1), restFrom = new Int32Array(T + 1); const back = [];
  for (let t = 0; t <= T; t++) { rest[t] = quiet[t]; restFrom[t] = 0; }
  for (let i = 0; i < N; i++) {
    const p = parts[i], sums = fit[p.sound], want = Math.max(3, p.size * unit * [1, 1.2, 1.5][p.end]);
    // People stretch the last word before a pause, so it may run much longer.
    const most = [40, 60, 90][p.end], strict = [2.4, 2.4, 0.9][p.end];
    const best = new Float64Array(T + 1).fill(-Infinity), long = new Int32Array(T + 1);
    for (let t = 2; t <= T; t++) for (let d = 2; d <= Math.min(most, t); d++) {
      const s = rest[t - d] + sums[t] - sums[t - d] - strict * Math.log(d / want) ** 2;
      if (s > best[t]) { best[t] = s; long[t] = d; }
    }
    back.push({ long, restFrom });
    // A silence may follow a word. It is expected after punctuation. Elsewhere it is unlikely,
    // and the longer it lasts the less likely it is.
    const next = parts[i + 1], after = new Float64Array(T + 1), from = new Int32Array(T + 1);
    const cost = !next ? 0 : next.pause ? 1 : next.opens ? 9 : Infinity, drag = !next || next.stop ? 0 : next.pause ? 0.3 : 0.5, skip = next?.stop ? 14 : 0;
    let held = -Infinity, start = 0;
    for (let t = 0; t <= T; t++) {
      const hush = quiet[t] - drag * t;
      if (best[t] - cost - hush > held) { held = best[t] - cost - hush; start = t; }
      after[t] = best[t] - skip; from[t] = t;
      if (held + hush > after[t]) { after[t] = held + hush; from[t] = start; }
    }
    rest = after; restFrom = from;
  }
  // Walk back from the end to read off the winning times.
  let t = restFrom[T];
  for (let i = N - 1; i >= 0; i--) {
    const d = back[i].long[t]; parts[i].at = (t - d) * FRAME * 1000; parts[i].ms = d * FRAME * 1000;
    t = back[i].restFrom[t - d];
  }
  // How loud she is between two moments, from 0 (quiet) to 1 (her loudest).
  return (from, to) => {
    const part = loud.slice(Math.floor(from / 10), Math.max(Math.floor(from / 10) + 1, Math.ceil(to / 10)));
    return Math.max(0, Math.min(1, 1 + part.reduce((a, b) => a + b, 0) / part.length / 22));
  };
}
