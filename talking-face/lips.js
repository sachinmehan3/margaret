// Turns her words into smooth mouth movement.
// The rules come from two papers:
//   JALI (Edwards and others, 2016): which sounds must close the lips, which leave them alone,
//   and how early and late each one starts and ends.
//   Cohen and Massaro (1993): every sound pulls on its neighbours, so shapes blend and never pop.

// Pronunciations from CMUdict (Copyright 1993-2015 Carnegie Mellon University), as sound symbols.
// A, I, O and W are the vowels in "day", "my", "go" and "now". The mark before a vowel means stress.
const SAY = {
  "a": "ə", "about": "əbˈWt", "asking": "ˈæskɪŋ", "came": "kˈAm", "can": "kˈæn", "cold": "kˈOld",
  "come": "kˈʌm", "dear": "dˈɪɹ", "don't": "dˈOnt", "floor": "flˈɔɹ", "going": "ɡˈOɪŋ", "i": "ˈI",
  "i'm": "ˈIm", "in": "ɪn", "it": "ˈɪt", "just": "ʤˈʌst", "last": "lˈæst", "lay": "lˈA",
  "listening": "lˈɪsənɪŋ", "mind": "mˈInd", "no": "nˈO", "not": "nˈɑt", "now": "nˈW", "on": "ˈɑn",
  "rug": "ɹˈʌɡ", "said": "sˈɛd", "saying": "sˈAɪŋ", "shower": "ʃˈWɜɹ", "slipped": "slˈɪpt", "slips": "slˈɪps",
  "so": "sˈO", "someone": "sˈʌmwˌən", "something": "sˈʌmθɪŋ", "stop": "stˈɑp", "tea": "tˈi", "thank": "θˈæŋk",
  "that": "ðˈæt", "the": "ðə", "there": "ðˈɛɹ", "to": "tˈu", "today": "tədˈA", "until": "əntˈɪl",
  "want": "wˈɑnt", "was": "wˈɑz", "what": "wˈʌt", "who's": "hˈuz", "winter": "wˈɪntɜɹ", "wireless": "wˈIɹlɪs",
  "you": "jˈu",
};
const QUIET_WORDS = new Set("a and at can for i i'm in it of on so that the there to until was you".split(" "));

// jaw: how far it opens. lips: face shapes. pull: how strongly it wins over its neighbours, for jaw and lips.
// sound: its fingerprint for the timing. size: its usual length. reach: how far it spreads, in ms.
const both = (name, v) => ({ [name + "Left"]: v, [name + "Right"]: v });
const V = (jaw, lips, more) => ({ jaw, lips, pull: [1.7, 1.3], sound: "vowel", size: 1, reach: 48, vowel: true, ...more });
const C = (jaw, lips, pull, sound, size, reach = 40) => ({ jaw, lips, pull, sound, size, reach });
const round = { pull: [1.7, 2.8], reach: 62 };
const AH = V(0.36, { ...both("mouthLowerDown", 0.22), ...both("mouthUpperUp", 0.06) });
const IH = V(0.13, { ...both("mouthStretch", 0.18), ...both("mouthLowerDown", 0.18) });
const OO = V(0.09, { mouthPucker: 0.55, mouthFunnel: 0.18 }, round);
const TONGUE = [0.45, 0.04]; // tongue sounds leave the lips to their neighbours
const SOUNDS = {
  "ɑ": AH, "ʌ": V(0.24, { ...both("mouthLowerDown", 0.18) }), "ə": V(0.14, { ...both("mouthLowerDown", 0.12) }, { size: 0.6 }),
  "æ": V(0.31, { ...both("mouthStretch", 0.2), ...both("mouthLowerDown", 0.25), ...both("mouthUpperUp", 0.1) }),
  "ɛ": V(0.22, { ...both("mouthStretch", 0.16), ...both("mouthLowerDown", 0.22) }), "ɪ": IH,
  "i": V(0.08, { ...both("mouthStretch", 0.3), ...both("mouthSmile", 0.12), ...both("mouthLowerDown", 0.16) }),
  "ɔ": V(0.27, { mouthFunnel: 0.32 }, round), "u": OO, "ʊ": V(0.12, { mouthPucker: 0.32, mouthFunnel: 0.2 }, round),
  "ɜ": V(0.12, { mouthFunnel: 0.26, mouthPucker: 0.12 }), "o": V(0.21, { mouthFunnel: 0.34, mouthPucker: 0.2 }, round),
  "m": C(0, { ...both("mouthPress", 0.32), mouthRollLower: 0.16, mouthRollUpper: 0.12 }, [24, 12], "soft", 0.8, 26),
  "b": C(0, { ...both("mouthPress", 0.32), mouthRollLower: 0.16, mouthRollUpper: 0.12 }, [24, 12], "tap", 0.6, 26),
  "p": C(0, { ...both("mouthPress", 0.36), mouthRollLower: 0.18, mouthRollUpper: 0.12 }, [24, 12], "stop", 0.7, 26),
  "f": C(0.05, { mouthRollLower: 0.42, ...both("mouthUpperUp", 0.16) }, [5, 7], "breath", 0.9, 32),
  "v": C(0.05, { mouthRollLower: 0.36, ...both("mouthUpperUp", 0.14) }, [5, 7], "breath", 0.6, 32),
  "s": C(0.03, { ...both("mouthStretch", 0.14), ...both("mouthLowerDown", 0.22), ...both("mouthUpperUp", 0.06) }, [5, 0.7], "hiss", 1.1),
  "z": C(0.03, { ...both("mouthStretch", 0.14), ...both("mouthLowerDown", 0.2), ...both("mouthUpperUp", 0.06) }, [5, 0.7], "hiss", 0.8),
  "ʃ": C(0.05, { mouthFunnel: 0.4, ...both("mouthLowerDown", 0.12) }, [4, 2.4], "hush", 1.1, 58),
  "ʒ": C(0.05, { mouthFunnel: 0.38, ...both("mouthLowerDown", 0.12) }, [4, 2.4], "hush", 0.8, 58),
  "ʧ": C(0.05, { mouthFunnel: 0.38, ...both("mouthLowerDown", 0.12) }, [4, 2.4], "hush", 1.1, 58),
  "ʤ": C(0.05, { mouthFunnel: 0.36, ...both("mouthLowerDown", 0.12) }, [4, 2.4], "hush", 0.9, 58),
  "θ": C(0.09, { ...both("mouthLowerDown", 0.16) }, [2, 0.5], "breath", 0.9), "ð": C(0.09, { ...both("mouthLowerDown", 0.14) }, [2, 0.5], "soft", 0.5),
  "w": C(0.07, { mouthPucker: 0.62, mouthFunnel: 0.1 }, [2, 4], "soft", 0.7, 62), "ɹ": C(0.11, { mouthFunnel: 0.24, mouthPucker: 0.1 }, [0.8, 1], "soft", 0.7, 50),
  "t": C(0.07, {}, TONGUE, "stop", 0.6), "d": C(0.07, {}, TONGUE, "tap", 0.5), "n": C(0.08, {}, TONGUE, "soft", 0.7), "l": C(0.12, {}, TONGUE, "soft", 0.7),
  "k": C(0.12, {}, TONGUE, "stop", 0.7), "ɡ": C(0.12, {}, TONGUE, "tap", 0.6), "ŋ": C(0.12, {}, TONGUE, "soft", 0.8), "j": C(0.09, { ...both("mouthStretch", 0.12) }, [0.8, 0.5], "soft", 0.5),
  "h": C(0.14, {}, [0.3, 0.04], "breath", 0.5),
};
const GLIDES = { A: ["ɛ", "i"], I: ["ɑ", "ɪ"], O: ["o", "u"], W: ["ɑ", "u"], Y: ["ɔ", "ɪ"] }; // vowels that slide from one shape to another

export function soundsOf(text) {
  const words = text.split(/\s+/), parts = [];
  words.forEach((shown, n) => {
    const word = shown.toLowerCase().replace(/[^a-z']/g, ""), before = words[n - 1] ?? "", first = parts.length; let stress = 0;
    if (!SAY[word]) throw new Error(`No pronunciation for "${word}"`);
    const add = (s, size) => parts.push({ ...SOUNDS[s], s, word: n, stress, sound: "tkp".includes(s) && (stress || parts.length === first) ? "burst" : SOUNDS[s].sound, soft: QUIET_WORDS.has(word), size: SOUNDS[s].size * size,
      end: /[.?!]$/.test(shown) ? 2 : /,$/.test(shown) ? 1 : 0, opens: parts.length === first,
      pause: parts.length === first && /[.,?!]$/.test(before), stop: parts.length === first && /[.?!]$/.test(before) });
    for (const s of SAY[word]) {
      if (s === "ˈ" || s === "ˌ") { stress = 1; continue; }
      if (GLIDES[s]) { add(GLIDES[s][0], 1); add(GLIDES[s][1], 0.7); stress = 0; }
      else { add(s, stress && SOUNDS[s].vowel ? 1.25 : 1); if (SOUNDS[s].vowel) stress = 0; }
    }
  });
  return { words, parts };
}

const STEP = 10; // ms
const WIDER = 1.55, FULLER = 1.45; // how big the jaw and lip movements are
const soft = v => v < 0.35 ? v : 0.35 + 0.25 * Math.tanh((v - 0.35) / 0.25); // big shapes level off instead of shouting
export function mouthCurves(parts, loudAt, length) {
  const names = [...new Set(parts.flatMap(p => Object.keys(p.lips)))], n = Math.ceil(length / STEP) + 40;
  const curves = Object.fromEntries(["jawOpen", ...names].map(k => [k, new Float32Array(n)]));
  for (const p of parts) {
    const loud = loudAt(p.at, p.at + p.ms);
    // Loud, stressed vowels open wide. Small words like "the" barely move the mouth.
    p.force = p.vowel ? (0.5 + 0.65 * loud) * (p.stress ? 1.1 : 0.85) * (p.soft ? 0.7 : 1) : 1;
    p.loud = loud;
  }
  for (let i = 0; i < n; i++) {
    const t = i * STEP; let jaw = 0, jawPull = 0.06, lipPull = 0.06; const lips = {};
    for (const p of parts) {
      const from = p.at, to = p.at + p.ms * 0.75, away = t < from ? from - t : t > to ? t - to : 0;
      if (away > 400) continue;
      const near = Math.exp(-away / p.reach), a = p.pull[0] * near, b = p.pull[1] * near;
      jaw += a * p.jaw * p.force; jawPull += a; lipPull += b;
      for (const k in p.lips) lips[k] = (lips[k] ?? 0) + b * p.lips[k] * (p.vowel ? 0.6 + 0.4 * p.force : 1);
    }
    curves.jawOpen[i] = soft(WIDER * jaw / jawPull);
    for (const k in lips) curves[k][i] = soft(FULLER * lips[k] / lipPull);
  }
  return curves;
}
export const at = (curve, t) => { const x = Math.max(0, Math.min(curve.length - 1.001, t / STEP)), i = Math.floor(x); return curve[i] + (curve[i + 1] - curve[i]) * (x - i); };
