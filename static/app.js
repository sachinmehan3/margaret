// The page: listens, speaks, and shows Margaret and how much she trusts the student. All decisions are made on the server.

const $ = (id) => document.getElementById(id);
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
const synth = window.speechSynthesis;
// Only Chrome and Edge do this well. Safari's version is unreliable and can depend on Siri being on,
// and Brave and others have the feature but aren't allowed to use the service behind it.
const browserHears = Boolean(Recognition) && /Chrome|Edg\//.test(navigator.userAgent)
  && Boolean(navigator.userAgentData?.brands.some((b) => ["Google Chrome", "Microsoft Edge"].includes(b.brand)));
const DEAD = 0.00005, SILENT = 0.0005, FAINT = 0.006; // loudness of the loudest moment; ordinary speech is about 0.1

const state = {
  socket: null,
  provider: { provider: "demo" }, // a visitor's key lives here, in memory only
  turn: 0,
  typing: false,
  mood: { trust: 35, stage: "wary", face: "wary" },
  unspoken: [], // words of her reply that are waiting for the AI voice
  releasedAt: null, // when the student stopped talking
  waits: [], // from the student stopping to Margaret's voice starting
};

// ------------------------------------------------------------ her 3D face

// She is drawn in 3D if this computer can do it, and in the five pictures if it can't.
// The swap never happens during a visit, so she doesn't change in front of the student.
const live = {
  face: null, // what moves her, once she has loaded
  loading: null,
  on: false,
  worker: null,
  jobs: new Map(), // lines whose lip movements are being worked out

  load() {
    this.loading ??= (async () => {
      if (!window.DecompressionStream || !window.WebGL2RenderingContext) throw new Error("This browser can't show her in 3D");
      const { bringToLife } = await import("/static/face.js");
      this.face = await bringToLife($("live"), () => this.fail());
      this.worker = new Worker("/static/lips-worker.js", { type: "module" });
      this.worker.onmessage = ({ data }) => { this.jobs.get(data.id)?.(data); this.jobs.delete(data.id); };
      if (document.body.dataset.screen === "intro") this.show();
      else this.face.rest();
    })().catch((error) => { console.warn("Using her drawings instead of 3D:", error); this.fail(); });
    return this.loading;
  },

  fail() {
    this.hide();
    this.face = null;
    $("live").replaceChildren();
    $("show-live").checked = false;
    $("show-live").disabled = true;
    $("live-message").textContent = "3D doesn't work well on this device, so you'll see drawings of her.";
  },

  show() {
    if (!this.face || !$("show-live").checked) return;
    this.on = true;
    document.body.classList.remove("drawn");
    document.body.classList.add("live");
    this.face.mood(faces.wanted);
    this.face.wake();
  },

  hide() {
    this.on = false;
    document.body.classList.remove("live");
    this.face?.rest();
    this.draw();
  },

  // Her pictures are only downloaded if they are needed.
  draw() {
    for (const img of document.querySelectorAll(".portrait img[data-src]")) { img.src = img.dataset.src; img.removeAttribute("data-src"); }
    document.body.classList.add("drawn");
  },

  // How her mouth moves for a line. Without a clip, as with the browser's own voice, the timing is a guess.
  async lips(item, clip) {
    if (!this.on || item.who !== "margaret" || !item.sounds) return null;
    const id = ++this.jobs.last, samples = clip?.getChannelData(0).slice();
    const answer = new Promise((resolve) => { this.jobs.set(id, resolve); });
    this.worker.postMessage({ id, text: item.text, sounds: item.sounds, samples, rate: clip?.sampleRate }, samples ? [samples.buffer] : []);
    return Promise.race([answer, new Promise((r) => { setTimeout(r, 600, null); })]); // her voice matters more than her lips
  },
};
live.jobs.last = 0;

// ---------------------------------------------------------------- speaking

// How many letters of the text Margaret has said at each 20 ms of a clip. The voice service doesn't
// say when each word comes, so this works it out from the sound: her longest pauses are the ends of
// her sentences, and within a sentence only the moments with sound count.
const PAUSE_WEIGHT = 0.3;
function lettersSaid(samples, rate, text) {
  const step = Math.round(rate / 50), loudness = [];
  for (let from = 0; from + step <= samples.length; from += step) {
    let sum = 0;
    for (let i = from; i < from + step; i++) sum += samples[i] * samples[i];
    loudness.push(Math.sqrt(sum / step));
  }
  const quiet = loudness.reduce((a, b) => Math.max(a, b), 0) * 0.06, spoken = loudness.map((l) => l > quiet);
  for (let i = 0; i < spoken.length; i++) { // a click shorter than any word is not speech
    if (!spoken[i]) continue;
    const from = i;
    while (spoken[i]) i++;
    if (i - from <= 3) spoken.fill(false, from, i);
  }
  const first = spoken.indexOf(true), last = spoken.lastIndexOf(true);

  const pauses = [];
  for (let i = first; i < last; i++) {
    if (spoken[i]) continue;
    const from = i;
    while (!spoken[i]) i++;
    if (i - from >= 7) pauses.push({ from, length: i - from });
  }
  let sentences = text.match(/[^.!?\u2026]*[.!?\u2026]+\S*\s*|[^.!?\u2026]+$/g) ?? [text];
  if (pauses.length < sentences.length - 1) sentences = [text]; // she ran some together

  // Choose the pauses that split the sound like the sentences split the text, preferring long ones,
  // because she can also stop at a comma.
  const soFar = [0];
  for (const s of spoken) soFar.push(soFar.at(-1) + s);
  const longest = pauses.sort((a, b) => b.length - a.length).slice(0, 9), options = [...longest].sort((a, b) => a.from - b.from);
  const lengths = sentences.map((s) => s.trim().length), letters = lengths.reduce((a, b) => a + b, 0);
  let ends = [], best = Infinity;
  const choose = (n, from, at, cost, picked) => {
    if (cost >= best) return;
    const misfit = (to) => Math.abs((soFar[to] - soFar[at]) / (soFar.at(-1) || 1) - lengths[n] / letters);
    if (n === sentences.length - 1) {
      const total = cost + misfit(spoken.length);
      if (total < best) { best = total; ends = picked; }
      return;
    }
    for (let i = from; i < options.length; i++) {
      choose(n + 1, i + 1, options[i].from, cost + misfit(options[i].from) + PAUSE_WEIGHT * (1 - options[i].length / longest[0].length), [...picked, options[i].from]);
    }
  };
  choose(0, 0, 0, 0, []);
  if (!ends.length) sentences = [text];

  const reached = [];
  let before = 0, start = 0;
  sentences.forEach((sentence, n) => {
    const end = ends[n] ?? spoken.length, total = spoken.slice(start, end).filter(Boolean).length || 1;
    // Half a letter short of the next word until she makes a sound, so it isn't written early.
    for (let i = start, heard = 0; i < end; i++) { heard += spoken[i]; reached.push(before - 0.5 + (heard && 0.5 + sentence.length * (heard - 1) / total)); }
    before += sentence.length;
    start = end;
  });
  return reached;
}

const voice = {
  queue: [],
  current: null,
  ai: null, // the name of Margaret's AI voice, if the server has one
  useAi: true, // the visitor can pick a browser voice instead
  clips: new Map(), // sounds the server is still making, by id
  playing: null, // the AI clip being heard now
  sound: null,
  heard: "", // what the student has actually heard of this reply
  pen: null, // the timer that writes her words as she says them
  margaret: null,

  load() {
    const english = synth?.getVoices().filter((v) => v.lang.startsWith("en")) ?? [];
    const best = this.ai ? [new Option(`${this.ai} (AI voice, sounds best)`, "ai")] : [];
    if (!english.length) { $("voice").replaceChildren(...best); return; }
    // Best first: natural Australian and British voices, then whatever is there.
    const wanted = [/Natasha/, /Sonia/, /Libby/, /Google UK English Female/, /Catherine/, /Hazel/, /Karen/, /Martha/, /Serena/];
    const pick = wanted.map((re) => english.find((v) => re.test(v.name))).find(Boolean);
    const chosen = $("voice").value;
    $("voice").replaceChildren(...best, ...english.map((v) => new Option(`${v.name.replace(/^Microsoft /, "")} (${v.lang})`, v.name)));
    this.margaret = english.find((v) => v.name === chosen) || pick || english[0];
    $("voice").value = this.ai && this.useAi ? "ai" : this.margaret.name;
    // The app must never sound like Margaret when it steps in.
    this.guide = english.find((v) => /Google US English|Jenny|Aria|Guy|Mark|David|Samantha/.test(v.name) && v !== this.margaret)
      || english.find((v) => v !== this.margaret);
  },

  // Browsers only allow sound after a click, so call this from one.
  unlock() {
    try { this.sound ??= new AudioContext(); this.sound.resume(); } catch { /* the browser's voice still works */ }
  },

  // words: the hidden words on the page that belong to this text, shown one by one as she speaks.
  // sounds: how each word is pronounced, for her lips.
  say(text, who, turn, clip = null, words = [], sounds = null) {
    if (!synth && !clip) { this.heard += ` ${text}`; this.show(words); return; }
    this.queue.push({ text, who, turn, clip, words, sounds, before: "", began: false });
    if (!this.current) this.next();
  },

  // The server is making this line. If it takes too long, the browser reads it instead.
  expect(id) {
    let settle;
    const clip = new Promise((resolve) => { settle = resolve; });
    this.clips.set(id, settle);
    setTimeout(settle, 9000, null);
    return clip;
  },

  async arrived(id, data) {
    const settle = this.clips.get(id);
    this.clips.delete(id);
    if (!settle) return;
    try {
      if (!data || this.sound?.state !== "running") throw new Error("no sound");
      settle(await this.sound.decodeAudioData(Uint8Array.from(atob(data), (c) => c.charCodeAt(0)).buffer));
    } catch { settle(null); }
  },

  async next() {
    const item = this.queue.shift();
    this.current = item ?? null;
    if (!item) { document.body.classList.remove("speaking"); return; }
    item.before = this.heard;
    const clip = item.clip && await item.clip;
    const lips = await live.lips(item, clip);
    if (this.current !== item) return; // stopped while waiting
    item.lips = lips;
    if (clip) this.play(item, clip);
    else this.readAloud(item);
  },

  show(words) {
    for (const word of words) word.classList.add("said");
    if (words.length) status("");
  },

  // reached() says how many letters of the line she has got to.
  writeAlong(item, reached) {
    clearInterval(this.pen);
    if (!item.words.length) return;
    const starts = [];
    let letters = 0;
    for (const word of item.words) { starts.push(letters); letters += word.textContent.length + 1; }
    const write = () => { const at = reached(); this.show(item.words.filter((_, i) => starts[i] <= at)); };
    write();
    this.pen = setInterval(write, 40);
  },

  begin(item) {
    item.began = true;
    document.body.classList.toggle("speaking", item.who === "margaret");
    if (item.who === "margaret" && state.releasedAt) {
      state.waits.push(performance.now() - state.releasedAt);
      state.releasedAt = null;
    }
  },

  finish(item) {
    if (this.current !== item) return; // cancelled
    this.playing = null;
    live.face?.hush();
    clearInterval(this.pen);
    this.show(item.words);
    this.heard = `${item.before} ${item.text}`;
    this.next();
  },

  play(item, clip) {
    const source = this.sound.createBufferSource();
    source.buffer = clip;
    source.connect(this.sound.destination);
    source.onended = () => this.finish(item);
    this.playing = { source };
    const said = lettersSaid(clip.getChannelData(0), clip.sampleRate, item.text), from = this.sound.currentTime;
    source.start();
    this.begin(item);
    // The speakers run a little behind the browser's clock, so her lips follow what is coming out of them now.
    if (live.on && item.who === "margaret") live.face.speak(item.lips?.curves, () => (this.sound.currentTime - (this.sound.outputLatency || this.sound.baseLatency || 0) - from) * 1000);
    this.writeAlong(item, () => said[Math.floor((this.sound.currentTime - from) * 50)] ?? Infinity);
  },

  readAloud(item) {
    if (!synth) { this.begin(item); this.finish(item); return; }
    // If the browser's voice never starts, her words must still appear.
    setTimeout(() => { if (this.current === item && !item.began && item.who === "margaret") this.show([...$("line").querySelectorAll(".word")]); }, 4000);
    const speech = new SpeechSynthesisUtterance(item.text);
    const chosen = item.who === "margaret" ? this.margaret : this.guide;
    if (chosen) { speech.voice = chosen; speech.lang = chosen.lang; }
    speech.rate = item.who === "margaret" ? { closed: 1.08, wary: 1, open: 0.95 }[state.mood.stage] ?? 1 : 1;
    speech.pitch = item.who === "margaret" ? 0.92 : 1;
    let letter = null; // most voices report each word as they reach it. For the rest, go by the clock
    speech.onstart = () => {
      if (this.current !== item) return;
      const from = performance.now();
      this.begin(item);
      this.writeAlong(item, () => letter ?? (performance.now() - from) / 1000 * 14 * speech.rate);
      if (live.on && item.who === "margaret") live.face.speak(item.lips?.curves, () => reached(performance.now()));
    };
    // Where her lips are in the guessed timing. Each word the voice reports pulls them back into step.
    let since = 0, place = 0, off = 0;
    const reached = (now) => { since ||= now; return place + (now - since) * speech.rate + off * Math.exp(-(now - since) / 80); };
    speech.onboundary = (e) => {
      letter = e.charIndex;
      const start = item.lips?.starts?.[item.text.slice(0, e.charIndex).split(/\s+/).filter(Boolean).length];
      if (start === undefined || (e.name && e.name !== "word")) return;
      const now = performance.now(), was = reached(now);
      since = now; place = start; off = was - start;
    };
    speech.onend = speech.onerror = () => this.finish(item);
    synth.speak(speech);
  },

  // Stops at once. Returns true if Margaret was cut off, which she can't be before she has started.
  stop() {
    // Her clips end with up to two seconds of silence, and answering during that isn't talking over her.
    const item = this.current, unsaid = [item, ...this.queue].some((i) => i?.who === "margaret"
      && (!i.words.length || i.words.some((w) => !w.classList.contains("said"))));
    const wasTalking = item?.who === "margaret" && item.began && unsaid;
    clearInterval(this.pen);
    if (wasTalking) {
      // The words on the page are the ones they heard. The rest stay unwritten.
      this.heard = [item.before, ...item.words.filter((w) => w.classList.contains("said")).map((w) => w.textContent)].join(" ");
    } else {
      // Cut off before she made a sound. The server counts the reply as given, so show it.
      for (const waiting of [item, ...this.queue]) if (waiting?.who === "margaret") this.show(waiting.words);
    }
    this.queue = [];
    this.current = null;
    live.face?.hush();
    this.clips.clear();
    if (this.playing) {
      const { source } = this.playing;
      this.playing = null;
      source.stop();
    }
    synth?.cancel();
    document.body.classList.remove("speaking");
    return wasTalking;
  },
};
if (synth) { voice.load(); synth.onvoiceschanged = () => voice.load(); }

function knockSound() {
  try {
    const audio = new AudioContext();
    for (const at of [0, 0.19, 0.38]) {
      const osc = audio.createOscillator(), gain = audio.createGain();
      osc.frequency.setValueAtTime(170, audio.currentTime + at);
      osc.frequency.exponentialRampToValueAtTime(60, audio.currentTime + at + 0.08);
      gain.gain.setValueAtTime(0.5, audio.currentTime + at);
      gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + at + 0.12);
      osc.connect(gain).connect(audio.destination);
      osc.start(audio.currentTime + at);
      osc.stop(audio.currentTime + at + 0.15);
    }
    setTimeout(() => audio.close(), 1000);
  } catch { /* the visit works without the sound */ }
}

// --------------------------------------------------------------- listening

const ear = { active: null, pressedAt: 0, latched: false, browserFailed: false, serverHears: false, mic: null, last: null, wantsWav: false, emptyHolds: 0, mics: [], micId: "", micName: "", silentHolds: 0, deadMics: new Set() };
const MAX_RECORDING_MS = 60000;

// Chrome and Edge turn speech into text themselves. Other browsers record it for the server to do.
function howToListen() {
  const canRecord = ear.serverHears && window.MediaRecorder && navigator.mediaDevices?.getUserMedia;
  if (browserHears && !ear.browserFailed) return "browser";
  if (canRecord) return "record";
  return Recognition && !ear.browserFailed ? "browser" : null;
}

function startListening() {
  if (ear.active || state.typing || document.body.dataset.screen !== "visit") return;
  const how = howToListen();
  if (!how) { setTyping(true); status("Voice input isn't available in this browser, so you can type here instead."); return; }
  const interrupted = cutIn();
  if (live.on) live.face.attend();
  if (how === "record") { record(interrupted); return; }
  const rec = new Recognition();
  rec.lang = "en-AU";
  rec.continuous = true;
  rec.interimResults = true;
  let text = "", began = null, ended = null, problem = "";
  rec.onresult = (e) => {
    began ??= performance.now();
    ended = performance.now();
    text = Array.from(e.results, (r) => r[0].transcript).join(" ").replace(/\s+/g, " ").trim();
    $("you").textContent = text;
  };
  rec.onspeechstart = () => { began ??= performance.now(); };
  rec.onerror = (e) => { problem = e.error; };
  rec.onend = () => {
    if (ear.active !== rec) return;
    ear.active = null;
    ear.latched = false;
    showListening(false);
    if (text) {
      ear.emptyHolds = 0;
      sendLine(text, wordsPerMinute(text, (ended - began) / 1000), interrupted);
    } else if (["service-not-allowed", "network", "language-not-supported"].includes(problem) && ear.serverHears) {
      ear.browserFailed = true; // some browsers have the feature but block it, so record instead
      status("Your browser couldn't turn that into text. Hold the button and say it again.");
    } else {
      if (!problem || problem === "no-speech") ear.emptyHolds += 1;
      if (ear.emptyHolds >= 2 && ear.serverHears) ear.browserFailed = true; // try recording instead next time
      status({
        "not-allowed": "The microphone is blocked. Allow it in your browser's address bar, or type instead.",
        "service-not-allowed": "This browser won't turn speech into text. Type instead, or try Chrome or Edge.",
        "audio-capture": "No microphone found. Plug one in, or type instead.",
        network: "Speech recognition couldn't connect. Try again, or type instead.",
      }[problem] ?? "Nothing was heard. Hold the button while you speak.");
    }
  };
  ear.active = rec;
  try { rec.start(); showListening(true); } catch { ear.active = null; }
}

async function record(interrupted) {
  const job = { stop() { job.released = true; if (job.recorder?.state === "recording") job.recorder.stop(); } };
  ear.active = job;
  const done = (message) => { ear.active = null; ear.latched = false; showListening(false); if (message) status(message); };
  $("talk-label").textContent = "One moment";
  try {
    if (!ear.mic?.active) await openMic();
  } catch (error) {
    done(error.name === "NotFoundError" ? "No microphone found. Plug one in, or type instead."
      : "The microphone is blocked. Allow it for this page in your browser's settings, or type instead.");
    return;
  }
  // The first time, the browser asks for permission and they let go of the button to answer.
  if (job.released || document.body.dataset.screen !== "visit") { done("The microphone is ready. Hold the button while you speak."); return; }

  const kind = ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg;codecs=opus"].find((k) => MediaRecorder.isTypeSupported(k));
  const recorder = job.recorder = new MediaRecorder(ear.mic, kind ? { mimeType: kind, audioBitsPerSecond: 48000 } : {});
  const parts = [], began = performance.now(), limit = setTimeout(stopListening, MAX_RECORDING_MS);
  recorder.ondataavailable = (e) => { if (e.data.size) parts.push(e.data); };
  recorder.onstop = async () => {
    clearTimeout(limit);
    const seconds = (performance.now() - began) / 1000;
    if (navigator.maxTouchPoints > 1) closeMic(); // phones play her voice quietly while the microphone is open
    done("");
    if (seconds < 0.5 || document.body.dataset.screen !== "visit") { status("Nothing was heard. Hold the button while you speak."); return; }
    status("One moment");
    const recording = await new Blob(parts).arrayBuffer();
    let wav = null, loudest = 1;
    try { ({ wav, loudest } = await toWav(recording.slice(0))); } catch { if (recording.byteLength < 1000) loudest = 0; } // empty, or can't be checked here, so let the server try
    if (loudest < SILENT) {
      ear.silentHolds += 1;
      nothingHeard(loudest < DEAD || ear.silentHolds > 1);
      return;
    }
    ear.silentHolds = 0;
    ear.deadMics.clear();
    ear.last = { seconds, interrupted, wav, faint: loudest < FAINT };
    if (ear.wantsWav && wav) sendAudio("audio/wav", wav);
    else sendAudio(recorder.mimeType || kind || "", recording);
  };
  recorder.start();
  showListening(true);
  if (ear.latched) $("talk-label").textContent = "Listening, tap to stop";
}

// Turn any browser's recording into plain 16 kHz WAV, the only kind the backup service accepts.
// Also returns how loud the loudest moment was, because speech-to-text makes up words from silence.
async function toWav(recording) {
  const sound = (await new OfflineAudioContext(1, 1, 16000).decodeAudioData(recording)).getChannelData(0);
  let loudest = 0;
  for (let i = 0; i + 800 <= sound.length; i += 800) { // 50 milliseconds at a time
    let total = 0;
    for (let j = i; j < i + 800; j++) total += sound[j] * sound[j];
    loudest = Math.max(loudest, Math.sqrt(total / 800));
  }
  const view = new DataView(new ArrayBuffer(44 + sound.length * 2));
  const word = (at, letters) => [...letters].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
  word(0, "RIFF"); view.setUint32(4, 36 + sound.length * 2, true); word(8, "WAVEfmt ");
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, 16000, true); view.setUint32(28, 32000, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true);
  word(36, "data"); view.setUint32(40, sound.length * 2, true);
  sound.forEach((v, i) => view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, v)) * 32767, true));
  return { wav: view.buffer, loudest };
}

function sendAudio(mime, buffer) {
  const bytes = new Uint8Array(buffer);
  let raw = "";
  for (let i = 0; i < bytes.length; i += 32768) raw += String.fromCharCode(...bytes.subarray(i, i + 32768));
  send({ type: "audio", mime, data: btoa(raw), faint: Boolean(ear.last?.faint) });
}

// Browsers can ignore a request for the computer's default microphone and open another one,
// so check which one was opened and, if it is wrong, ask for the exact one.
async function openMic() {
  const open = (deviceId) => navigator.mediaDevices.getUserMedia({ audio: { deviceId, echoCancellation: true, noiseSuppression: true } });
  const labelOf = (stream) => stream.getAudioTracks()[0]?.label ?? "";
  let mic;
  try { mic = await open(ear.micId ? { exact: ear.micId } : "default"); }
  catch (error) {
    if (!ear.micId || error.name === "NotAllowedError") throw error;
    ear.micId = ""; // the chosen one was unplugged
    mic = await open("default");
  }
  const all = (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "audioinput" && d.label);
  const real = all.filter((d) => !["default", "communications"].includes(d.deviceId));
  const usual = all.find((d) => d.deviceId === "default")?.label ?? ""; // such as "Default - External Microphone"
  const right = real.find((d) => usual.endsWith(d.label));
  if (right && !ear.micId && !labelOf(mic).endsWith(right.label)) {
    const exact = await open({ exact: right.deviceId }).catch(() => null);
    if (exact) { mic.getTracks().forEach((track) => track.stop()); mic = exact; }
  }
  ear.mic = mic;
  ear.micName = labelOf(mic);
  ear.mics = right ? [right, ...real.filter((d) => d !== right)] : real;
  $("mic").replaceChildren(new Option("Your computer's default", ""), ...ear.mics.map((d) => new Option(d.label, d.deviceId)));
  $("mic").value = ear.micId;
}

function nothingHeard(noSignal = false) {
  state.releasedAt = null;
  const used = ear.mics.find((d) => ear.micName.endsWith(d.label));
  if (noSignal && used) {
    ear.deadMics.add(used.deviceId);
    const next = ear.mics.find((d) => !ear.deadMics.has(d.deviceId));
    ear.silentHolds = 0;
    closeMic();
    if (next) {
      ear.micId = $("mic").value = next.deviceId;
      status(`No sound came from "${used.label}", so it may be muted. Now using "${next.label}". Hold the button and say it again.`);
      return;
    }
    ear.deadMics.clear();
    ear.micId = $("mic").value = "";
    status("No sound came from any microphone. Check that yours is on and not muted, or type instead.");
    return;
  }
  status(ear.micName ? `Nothing was heard from "${ear.micName}". If that's the wrong microphone, choose another in Settings.`
    : "Nothing was heard. Hold the button while you speak.");
}

function closeMic() {
  ear.mic?.getTracks().forEach((track) => track.stop());
  ear.mic = null;
}

function wordsPerMinute(text, seconds) {
  const words = text.split(" ").length;
  // Short bursts give silly numbers, so only measure a proper sentence.
  return words >= 8 && seconds > 1.5 ? Math.round((words / seconds) * 60) : null;
}

function stopListening() {
  if (!ear.active) return;
  state.releasedAt = performance.now();
  $("talk-label").textContent = "One moment";
  ear.active.stop();
}

function showListening(on) {
  $("talk").classList.toggle("listening", on);
  $("talk-label").textContent = on ? "Listening" : "Hold to talk";
  if (on) status("");
}

// Hold to talk, or tap once to start and again to stop for anyone who can't hold a button.
function press() {
  if (ear.latched) { ear.latched = false; stopListening(); return; }
  ear.pressedAt = performance.now();
  startListening();
}
function release() {
  if (!ear.active || ear.latched || !ear.pressedAt) return;
  const quickTap = performance.now() - ear.pressedAt < 350;
  ear.pressedAt = 0;
  if (quickTap) { ear.latched = true; $("talk-label").textContent = "Listening, tap to stop"; } else stopListening();
}

// The student spoke over Margaret: tell the server what they really heard.
function cutIn() {
  const wasTalking = voice.stop();
  if (wasTalking) send({ type: "interrupted", turn: state.turn, heard: voice.heard.trim() });
  return wasTalking;
}

// ------------------------------------------------------------ conversation

const send = (msg) => { if (state.socket?.readyState === WebSocket.OPEN) state.socket.send(JSON.stringify(msg)); };
const status = (text) => { $("status").textContent = text; };

function sendLine(text, wordsPerMinute, interrupted) {
  $("you").textContent = `You said: ${text}`;
  $("line").textContent = "";
  fitWords();
  status("Margaret is thinking");
  state.releasedAt ??= performance.now();
  send({ type: "said", text, words_per_minute: wordsPerMinute, interrupted });
}

// Long replies get smaller type, so the words never run up into the Settings link.
function fitWords() {
  $("visit").classList.toggle("long", $("you").textContent.length + 2 * $("line").textContent.length > 330);
}

// A soft sound for how the student's line landed: three notes up if it earned her trust, two down
// if it cost some, and nothing for a line that did neither. Made here, so there is nothing to load.
const NOTES = { up: [[523, 0], [659, 0.09], [784, 0.18]], down: [[330, 0], [262, 0.15]] };

function chime(audio, way) {
  for (const [pitch, after] of NOTES[way]) {
    for (const [overtone, loudness, length] of [[1, 0.07, 0.42], [4, 0.012, 0.12]]) { // the short high one gives it a wooden tap
      if (way === "down" && overtone > 1) continue; // softer and duller, never a buzzer
      const note = audio.createOscillator(), volume = audio.createGain(), start = audio.currentTime + 0.02 + after;
      note.frequency.value = pitch * overtone;
      volume.gain.setValueAtTime(0, start);
      volume.gain.linearRampToValueAtTime(loudness, start + 0.012);
      volume.gain.exponentialRampToValueAtTime(0.0001, start + length);
      note.connect(volume).connect(audio.destination);
      note.start(start);
      note.stop(start + length);
    }
  }
}

function playTrust(change) {
  const way = change >= 4 ? "up" : change < 0 ? "down" : "";
  if (way && voice.sound && $("trust-sounds").checked) chime(voice.sound, way);
}

function showMood({ trust, stage, face, change }) {
  const before = state.mood.trust;
  state.mood = { trust, stage, face };
  document.body.dataset.stage = stage;
  document.documentElement.style.setProperty("--trust", `${trust}%`);
  $("meter").ariaValueNow = trust;
  $("meter").ariaValueText = { closed: "Closed off", wary: "Wary", open: "Open" }[stage];
  const shift = $("shift");
  shift.className = "shift";
  if (!change || trust === before) return;
  shift.style.left = `${Math.min(before, trust)}%`;
  shift.style.width = `${Math.abs(trust - before)}%`;
  void shift.offsetWidth; // starts the fade again if the last one is still running
  shift.classList.add(trust > before ? "gain" : "loss");
}

// The new picture fades in on top while the old one stays solid underneath, so she never
// goes see-through. One fade at a time, and if more changes arrive, only the latest is shown.
const faces = { shown: "wary", wanted: "wary", busy: false, top: 1 };
const FADE_MS = matchMedia("(prefers-reduced-motion: reduce)").matches ? 1 : 900;

async function showFace(face) {
  faces.wanted = face;
  if (live.on) { live.face.mood(face); return; }
  if (faces.busy) return;
  faces.busy = true;
  try {
    while (faces.shown !== faces.wanted) {
      const next = faces.wanted, img = document.querySelector(`.portrait img[data-face="${next}"]`);
      await img.decode(); // never fade in a half-loaded picture
      img.style.zIndex = ++faces.top;
      await img.animate([{ opacity: 0 }, { opacity: 1 }], { duration: FADE_MS, easing: "ease-in-out" }).finished;
      faces.shown = next;
    }
  } catch { /* the picture did not load, so she keeps the face she has */ }
  faces.busy = false;
}

const handlers = {
  mood(e) { showMood(e); playTrust(e.change); },
  face(e) { state.mood.face = e.face; }, // shown when her reply is ready, so her face changes once per reply
  turn_start(e) { state.turn = e.turn; state.unspoken = []; voice.heard = ""; },
  say(e) {
    // Every word takes its place at once but stays hidden until she says it, so nothing jumps about.
    const words = e.text.split(" ").map((text) => Object.assign(document.createElement("span"), { className: "word", textContent: text }));
    for (const word of words) $("line").append($("line").firstChild ? " " : "", word);
    fitWords();
    if (e.ai) state.unspoken.push(...words); // an AI clip follows when the reply is complete
    else voice.say(e.text, e.voice, e.turn, null, words, e.sounds);
  },
  turn_end(e) {
    showFace(state.mood.face);
    for (const clip of e.clips ?? []) voice.say(clip.text, "margaret", e.turn, voice.expect(clip.id), state.unspoken.splice(0, clip.text.split(" ").length), clip.sounds);
  },
  clip(e) { voice.arrived(e.id, e.data); },
  heard(e) {
    if (document.body.dataset.screen !== "visit" || !ear.last) return;
    const { seconds, interrupted } = ear.last;
    ear.last = null;
    if (e.text) sendLine(e.text, wordsPerMinute(e.text, seconds), interrupted);
    else { nothingHeard(); }
  },
  need_wav() { // the backup service can't read the browser's own format, so send the same words as WAV
    ear.wantsWav = true;
    if (ear.last?.wav) sendAudio("audio/wav", ear.last.wav);
    else if (ear.last) handlers.not_heard();
  },
  not_heard() { ear.last = null; state.releasedAt = null; status("That couldn't be turned into text. Try again, or type instead."); },
  pause(e) {
    voice.stop();
    status("");
    $("line").textContent = "";
    document.body.classList.add("away");
    $("pause-text").textContent = e.text;
    $("pause-resume").hidden = e.level === "urgent";
    $("pause-resume").textContent = e.level === "check" ? "I'm okay, carry on" : e.level === "trouble" ? "Try again" : "Go back to Margaret";
    $("pause-stop").textContent = e.level === "check" ? "I'd rather stop" : "Finish here";
    $("pause").showModal();
    voice.say(e.text, "guide", e.turn);
  },
  resumed() {
    document.body.classList.remove("away");
    showMood(state.mood);
    $("you").textContent = "";
    status("You're back with Margaret. Carry on when you're ready.");
  },
  limit(e) { status(e.text); },
  error(e) { state.releasedAt = null; $("finish").disabled = false; $("talk").disabled = false; status(e.text); },
  start_failed(e) { showScreen("intro"); $("intro-message").textContent = e.text; },
  feedback_started() { $("finish").disabled = $("talk").disabled = true; $("line").textContent = ""; $("you").textContent = ""; status("Writing your feedback. This takes a few seconds."); },
  feedback(e) { showReport(e); },
  models(e) {
    $("models").replaceChildren(...(e.models ?? []).map((m) => new Option(m, m)));
    $("models-message").textContent = e.error ?? `${e.models.length} models found. Start typing in the box to choose one.`;
  },
};

function connect() {
  return new Promise((resolve, reject) => {
    if (state.socket?.readyState === WebSocket.OPEN) return resolve();
    const socket = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
    socket.onopen = () => { state.socket = socket; resolve(); };
    socket.onerror = reject;
    socket.onmessage = (e) => { const msg = JSON.parse(e.data); handlers[msg.type]?.(msg); };
    socket.onclose = () => {
      if (state.socket === socket && document.body.dataset.screen === "visit") {
        voice.stop();
        showScreen("intro");
        $("intro-message").textContent = "The connection dropped and the visit ended. Knock again to start a new one.";
      }
    };
  });
}

async function knock() {
  $("intro-message").textContent = "";
  $("knock").disabled = true;
  voice.unlock();
  if (synth && !browserHears) { // Safari only allows speech later if some was started by a click
    const quiet = new SpeechSynthesisUtterance(" ");
    quiet.volume = 0;
    synth.speak(quiet);
  }
  knockSound();
  try {
    await connect();
    await new Promise((r) => setTimeout(r, 900));
    if ($("show-live").checked && !live.on) { // still loading, so give her a moment
      $("knock").textContent = "Waiting for Margaret";
      await Promise.race([live.load(), new Promise((r) => setTimeout(r, 6000))]);
    }
    if (!live.on) live.draw();
    Object.assign(state, { turn: 0, releasedAt: null, waits: [] });
    voice.heard = "";
    for (const id of ["you", "line", "status"]) $(id).textContent = "";
    state.unspoken = [];
    $("finish").disabled = $("talk").disabled = false;
    showScreen("visit");
    status("You knock and wait.");
    send({ type: "start", ...state.provider, voice: voice.useAi ? "ai" : "browser" });
    if (!howToListen()) { setTyping(true); status("Voice input isn't available in this browser, so you can type here instead."); }
  } catch {
    $("intro-message").textContent = "The app's server isn't answering. Check your internet and knock again.";
  } finally {
    $("knock").disabled = false;
    $("knock").textContent = "Knock on her door";
  }
}

function showScreen(name) {
  document.body.dataset.screen = name;
  if (name !== "visit") { ear.last = null; closeMic(); }
  document.body.classList.remove("away");
  if (name === "intro") { showMood({ trust: 35, stage: "wary", face: "wary" }); showFace("wary"); }
  if (name === "report") live.face?.rest(); // no need to draw her when she can't be seen
  else live.show();
  window.scrollTo(0, 0);
}

function setTyping(on) {
  state.typing = on;
  $("type-form").hidden = !on;
  $("talk").hidden = on;
  $("toggle-type").textContent = on ? "Talk instead" : "Type instead";
  if (on) $("typed").focus();
}

// ------------------------------------------------------------------ report

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function point(title, item) {
  const box = el("div", "", "point");
  box.append(el("h3", title), el("blockquote", `\u201c${item.quote}\u201d`), el("p", item.why));
  if (item.instead) box.append(el("p", `Next time, try: \u201c${item.instead.replace(/^["\u201c]|["\u201d]$/g, "")}\u201d`, "instead"));
  return box;
}

const REASONS = {
  acknowledged_feelings: "you recognised how she felt", offered_choice: "you gave her a choice", asked_permission: "you asked first",
  accepted_no: "you respected her no", protected_privacy: "you offered privacy or warmth", dismissed_feelings: "you brushed off her worry",
  gave_order: "you told her what to do", threatened: "it sounded like a threat", talked_down: "it talked down to her", ignored_no: "you carried on after she said no",
  assumed_reason: "you told her what was wrong instead of asking",
};
const GOOD = new Set(["acknowledged_feelings", "offered_choice", "asked_permission", "accepted_no", "protected_privacy"]);

function effect(step) {
  const up = step.change > 0;
  const named = (good) => step.signals.filter((s) => GOOD.has(s) === good).map((s) => REASONS[s]);
  if (step.change === 0) {
    // Her trust can't move further, but what they did still matters.
    const bad = named(false), list = bad.length ? bad : named(true);
    const same = step.trust === 100 && !bad.length ? "She already trusted you completely" : step.trust === 0 ? "Her trust was already gone" : "Her trust stayed the same";
    return `${same}${list.length ? `: ${list.join(", ")}` : ""}.`;
  }
  const why = named(up);
  if (!up && step.fast) why.push("you spoke very fast");
  if (!up && step.interrupted) why.push("you spoke over her");
  if (!why.length) why.push({ patient: "you were warm and unhurried", neutral: "you were polite", rushed: "it felt rushed", forceful: "it felt forceful" }[step.tone]);
  return `${up ? "She trusted you more" : "She trusted you less"}: ${why.join(", ")}.`;
}

function showReport(e) {
  const report = $("report");
  report.replaceChildren();
  voice.stop();
  const again = el("button", e.distressed ? "Back to the start" : "Visit Margaret again", "main");
  again.onclick = () => showScreen("intro");
  const actions = el("div", "", "actions");
  actions.append(again);

  if (e.distressed) {
    if (e.trouble) report.append(el("h1", "The app had a problem."),
      el("p", "It wasn't anything you did. There's no feedback on this visit, and nothing you said has been saved.", "summary"),
      el("p", "Please try again in a few minutes. If anything about the visit upset you, talk to your trainer today."), actions);
    else report.append(el("h1", "Stopping was the right call."),
      el("p", "Some of these conversations hit close to home. There's no feedback on this visit, and nothing you said has been saved.", "summary"),
      el("p", "Please talk to your trainer today about how it felt. You can come back to Margaret another time, or not at all."), actions);
  } else {
    report.append(el("h1", "How your visit went"), el("p", e.summary, "summary"));
    for (const [key, title] of [["communication", "Communication"], ["consent", "Consent"], ["dignity", "Dignity"]]) {
      if (!e.enough) break;
      const area = el("section", "", "area"), points = el("div");
      if (e[key].went_well) points.append(point("What worked", e[key].went_well));
      if (e[key].try_next) points.append(point("What to change", e[key].try_next));
      if (!points.children.length) points.append(el("p", "Nothing stood out here in this visit."));
      area.append(el("h2", title), points);
      report.append(area);
    }
    if (e.reason) {
      const why = el("section", "", "area"), found = el("div");
      found.append(el("p", e.reason.told ? e.reason.text : "She never told you. There was something behind her no, and she only shares it with someone she trusts. See if you can find out next time."));
      why.append(el("h2", "Her reason"), found);
      report.append(why);
    }
    if (e.journey?.length) {
      const journey = el("section", "", "journey"), list = el("ol");
      journey.append(el("h2", "How Margaret felt as you talked"), el("p", "Each bar shows how much she trusted you after what you said."));
      for (const step of e.journey) {
        const item = el("li"), mini = el("span", "", "mini"), leaf = el("span"), words = el("div");
        leaf.style.width = `${step.trust}%`;
        mini.append(leaf);
        words.append(el("span", `\u201c${step.text}\u201d`), el("small", effect(step)));
        item.append(mini, words);
        list.append(item);
      }
      journey.append(list);
      report.append(journey);
    }
    report.append(el("p", "This feedback was written by AI and can be wrong. Talk it through with your trainer."), actions);
    if (e.stats) {
      const waits = [...state.waits].sort((a, b) => a - b), details = el("details");
      const facts = [`${e.stats.turns} turns, ${e.stats.model_calls} AI calls, ${e.stats.input_tokens + e.stats.output_tokens} tokens.`];
      if (waits.length) facts.push(`From when you stopped talking to when Margaret spoke: usually ${(waits[Math.floor(waits.length / 2)] / 1000).toFixed(1)} seconds.`);
      if (e.stats.cost_usd !== undefined) facts.push(`AI cost: US$${e.stats.cost_usd.toFixed(4)}.`);
      details.append(el("summary", "Technical details"), el("p", facts.join(" ")));
      report.append(details);
    }
  }
  showScreen("report");
  report.focus();
}

// ---------------------------------------------------------------- settings

async function loadConfig() {
  const config = await (await fetch("/api/config")).json();
  ear.serverHears = config.speech;
  voice.ai = config.ai_voice;
  voice.load();
  $("voice-how").textContent = config.ai_voice ? " Her words then go to Groq to be spoken." : "";
  $("mic-choice").hidden = howToListen() !== "record";
  $("how-heard").textContent = howToListen() === "record"
    ? "While you hold the button, the page records you. The recording goes to Groq or Amazon Bedrock to be turned into text, and this app doesn't keep it."
    : "Your browser turns your speech into text, and Chrome and Edge use their own online services to do it.";
  const options = config.providers.map((p) => new Option(`${p.label}, with my own key`, p.id));
  if (config.demo) options.unshift(new Option("Demo, no key needed", "demo"));
  $("provider").replaceChildren(...options);
  const named = (host) => (host.includes("bedrock") ? "Amazon Bedrock" : host.includes("groq") ? "Groq" : host.includes("googleapis") ? "Google Gemini" : host);
  const spares = config.backup_hosts.map(named);
  const backup = spares.length ? ` (or ${spares.join(" or ")}, if that is down)` : "";
  $("google-note").hidden = !config.demo || !spares.includes("Google Gemini");
  $("where").textContent = config.demo ? named(config.demo_host) + backup : "the AI provider you choose";
  if (!config.demo) $("intro-message").textContent = "This copy has no demo key. Add your own key in Settings first.";
  showOwnKey();
}

function showOwnKey() {
  const provider = $("provider").value;
  $("own-key").hidden = provider === "demo";
  $("own-address").hidden = provider !== "custom";
}

function readProvider() {
  const provider = $("provider").value;
  if (provider === "demo") return { provider };
  return { provider, api_key: $("api-key").value.trim(), model: $("model").value.trim(), base_url: $("base-url").value.trim() };
}

$("open-privacy").onclick = () => $("privacy").showModal();
$("open-settings").onclick = () => { $("settings-note").hidden = document.body.dataset.screen !== "visit"; $("settings").showModal(); showVoiceLeft(); };

// Says whether the AI voice can be used right now, and why not if it can't.
async function showVoiceLeft() {
  if (!voice.ai) return;
  try {
    const v = await (await fetch("/api/voice-status")).json();
    const wait = v.back_in_minutes >= 90 ? `${Math.round(v.back_in_minutes / 60)} hours` : `${Math.max(1, v.back_in_minutes)} minutes`;
    const visits = `${v.visits} more ${v.visits === 1 ? "visit" : "visits"} today`;
    const left = !v.ready ? `${v.name} is resting, so visits use your browser's voice for now. She should be back in about ${wait}.`
      : v.exact ? `${v.name} can speak for about ${visits}.`
        : `${v.name} is ready, for up to ${visits}. It may be fewer, because her service only says how much is left once it runs out.`;
    const ago = v.problem_minutes_ago < 1 ? "just now" : v.problem_minutes_ago < 90 ? `${v.problem_minutes_ago} minutes ago` : `${Math.round(v.problem_minutes_ago / 60)} hours ago`;
    $("voice-left").textContent = left + (v.problem ? ` Last problem: ${v.problem.toLowerCase()} (${ago}).` : "");
  } catch { $("voice-left").textContent = ""; }
}
$("provider").onchange = () => { showOwnKey(); $("model").value = ""; $("models").replaceChildren(); };
$("settings").onclose = () => {
  state.provider = readProvider();
  if (state.provider.provider !== "demo") {
    $("where").textContent = $("provider").selectedOptions[0].text.replace(", with my own key", "");
    $("intro-message").textContent = "";
  }
};
$("show-live").onchange = () => {
  if (!$("show-live").checked) { live.hide(); showFace(faces.wanted); return; }
  live.load().then(() => live.show());
};
$("mic").onchange = () => { closeMic(); ear.deadMics.clear(); ear.silentHolds = 0; ear.micId = $("mic").value; };
$("voice").onchange = () => {
  voice.useAi = $("voice").value === "ai";
  if (!voice.useAi) voice.margaret = synth.getVoices().find((v) => v.name === $("voice").value);
  $("voice-message").textContent = "";
};
$("try-voice").onclick = async () => {
  voice.stop();
  voice.unlock();
  $("voice-message").textContent = "";
  if ($("voice").value !== "ai") { voice.say("Hello? Who's that at the door?", "margaret"); return; }
  try {
    const answer = await fetch("/api/voice-sample");
    if (!answer.ok) throw new Error();
    const clip = voice.sound.decodeAudioData(await answer.arrayBuffer());
    voice.say("Hello? Who's that at the door?", "margaret", 0, await clip);
  } catch { $("voice-message").textContent = "That voice isn't available right now, so Margaret will use your browser's voice."; }
};
$("load-models").onclick = async () => {
  $("models-message").textContent = "Asking the provider for its models.";
  try { await connect(); send({ type: "list_models", ...readProvider() }); } catch { $("models-message").textContent = "The app's server isn't answering."; }
};

// ---------------------------------------------------------------- controls

$("knock").onclick = knock;
const talk = $("talk");
talk.onpointerdown = (e) => { e.preventDefault(); talk.focus(); talk.setPointerCapture(e.pointerId); press(); };
talk.onpointerup = talk.onpointercancel = release;
talk.oncontextmenu = (e) => e.preventDefault();
const spaceTalks = (e) => e.code === "Space" && document.body.dataset.screen === "visit" && !state.typing
  && !document.querySelector("dialog[open]") && (e.target === talk || !e.target.closest("button, input, select, summary"));
document.addEventListener("keydown", (e) => { if (spaceTalks(e)) { e.preventDefault(); if (!e.repeat && !talk.disabled) press(); } });
document.addEventListener("keyup", (e) => { if (spaceTalks(e)) { e.preventDefault(); release(); } });

$("toggle-type").onclick = () => setTyping(!state.typing);
$("type-form").onsubmit = (e) => {
  e.preventDefault();
  const text = $("typed").value.trim();
  if (!text) return;
  $("typed").value = "";
  cutIn(); // cutting in by typing isn't rude, so it isn't counted against them
  sendLine(text, null, false);
  $("typed").focus();
};
$("finish").onclick = () => { cutIn(); send({ type: "finish" }); };
$("need-stop").onclick = () => { voice.stop(); send({ type: "stop" }); };
$("pause").oncancel = (e) => e.preventDefault(); // Escape shouldn't answer this question for them
$("pause-stop").onclick = () => { voice.stop(); $("pause").close(); send({ type: "stop" }); };
$("pause-resume").onclick = () => { voice.stop(); $("pause").close(); send({ type: "resume" }); };

loadConfig().catch(() => { $("intro-message").textContent = "The app's server isn't answering. Refresh the page."; });

// Load her 3D face once the page itself is ready. People who ask for less movement or less data get the drawings.
if (matchMedia("(prefers-reduced-motion: reduce)").matches || navigator.connection?.saveData) { $("show-live").checked = false; live.draw(); }
else if (document.readyState === "complete") live.load();
else window.addEventListener("load", () => live.load());
