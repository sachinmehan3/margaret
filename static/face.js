// Margaret's 3D face. app.js loads this after the page is ready, and shows her drawings if anything here fails.
//
// TalkingHead draws her, blinks, and moves her eyes and head. Her lips come from lips.js, and the moods are below.
// The app plays all the sound itself, so TalkingHead's own sound is switched off.

import * as THREE from "three";
import { TalkingHead } from "talkinghead";
import { at } from "./lips.js";

const both = (name, v) => ({ [`${name}Left`]: v, [`${name}Right`]: v });

// Gentler than the library's own moods, which are strong enough to look like a cartoon.
const FACES = {
  wary: { ...both("browDown", 0.45), browInnerUp: 0.1, ...both("mouthFrown", 0.5), ...both("mouthPress", 0.15) },
  annoyed: { ...both("browDown", 0.9), ...both("mouthFrown", 0.85), ...both("noseSneer", 0.1) },
  sad: { browInnerUp: 0.65, ...both("mouthFrown", 0.9) },
  unsure: { browInnerUp: 0.45, browOuterUpLeft: 0.35, ...both("eyeWide", 0.3) },
  warm: { mouthSmile: 0.8, ...both("cheekSquint", 0.35), browInnerUp: 0.15 },
};
// How each mood holds her eyelids: the upper lid lowered at the inner or outer corner, and the lower lid raised.
const LIDS = {
  wary: { lidInner: 0.3, lidOuter: 0.12, lidLower: 0.85 },
  annoyed: { lidInner: 0.62, lidOuter: 0.1, lidLower: 0.8 },
  sad: { lidInner: 0.15, lidOuter: 0.8, lidLower: 0 },
  unsure: { lidInner: 0, lidOuter: 0, lidLower: 0 },
  warm: { lidInner: 0, lidOuter: 0.15, lidLower: 0.75 },
};
const NOTHING = new Float32Array(2);
const SLOWEST_FRAME_MS = 60; // slower than this looks worse than a drawing

// Her file is stored compressed, and unpacked here.
async function unpack(url) {
  const answer = await fetch(url);
  if (!answer.ok) throw new Error(`Her 3D model answered ${answer.status}`);
  const bytes = await new Response(answer.body.pipeThrough(new DecompressionStream("gzip"))).blob();
  return URL.createObjectURL(bytes);
}

// Resolves to what the app needs to move her. onLost is called if the graphics chip gives up later.
export async function bringToLife(place, onLost) {
  const file = await unpack("/static/margaret/margaret.glb.gz");
  const head = new TalkingHead(place, {
    ttsEndpoint: "unused", // the class refuses to start without one
    lipsyncModules: [],
    // The library multiplies this by the screen's own ratio. Twice the resolution is sharp enough on any phone.
    modelPixelRatio: Math.min(devicePixelRatio, 2) / devicePixelRatio, modelFPS: 60,
    cameraRotateEnable: false, avatarIdleEyeContact: 0.5, avatarSpeakingEyeContact: 0.8, avatarSpeakingHeadMove: 0.5,
    lightAmbientColor: 0xfff1e0, lightAmbientIntensity: 0.9, lightDirectColor: 0xffdcb0, lightDirectIntensity: 5, lightDirectPhi: 1.0, lightDirectTheta: 0.7,
  });
  head.audioCtx.close();
  head.audioCtx = { state: "running", currentTime: 0, resume() {}, suspend() {} };

  let mood = "wary", speech = null;
  const mouth = {}, lids = [], held = { lidInner: 0, lidOuter: 0, lidLower: 0 };

  const still = { name: "pose", delay: [5000, 30000], vs: { pose: ["straight"] } };
  // She bows less than the library's characters. From above, a level mouth looks like a smile and calm eyes look sleepy.
  const upright = (a) => ({ ...a,
    idle: { ...a.idle, vs: { ...a.idle.vs, bodyRotateX: [[-0.09, 0.0]] } },
    speaking: { ...a.speaking, vs: { ...a.speaking.vs, bodyRotateX: [[-0.1, 0.02, 1, 2]] } },
  });
  const calm = head.animMoods.neutral;
  // The library's random mouth twitches are left out, because they made her mouth crooked while she spoke.
  const anims = calm.anims.filter((a) => a.name !== "mouth").map((a) => (a.name === "pose" ? still : a.name === "head" ? upright(a) : a));
  for (const [name, face] of Object.entries(FACES)) head.animMoods[name] = { ...calm, baseline: { ...face }, anims };

  // She nods a little when she is louder.
  head.audioAnalyzerNode = { getByteFrequencyData(bins) { bins.fill(speech ? 255 * Math.min(1, (mouth.jawOpen ?? 0) * 1.4) : 0); } };

  function rollLids(dt) {
    for (const k in held) held[k] += (LIDS[mood][k] - held[k]) * (1 - Math.exp(-dt / 250)); // settles in about half a second
    for (const { moved, blink, closed, half, side, shapes } of lids) {
      const shut = Math.min(1, moved[blink] + (moved[closed] ?? 0));
      moved[half] = 4 * shut * (1 - shut); // a straight line would take her eyelids through her eyeballs, so bend around them
      for (const k in held) moved[shapes[k + side]] = held[k] * (1 - shut); // a blink takes over, or the lids would close too far
    }
  }

  // Runs before every picture.
  head.opt.update = (dt) => {
    rollLids(dt);
    const t = speech ? speech.clock() : 0;
    for (const shape of new Set([...Object.keys(mouth), ...Object.keys(speech?.curves ?? {})])) {
      if (!head.mtAvatar[shape]) continue;
      const rest = 0.8 * (FACES[mood][shape] ?? 0); // the mood shows a little less on her mouth while she talks
      if (speech) mouth[shape] = rest + Math.min(1, Math.max(0, t / 120)) * at(speech.curves[shape] ?? NOTHING, t);
      else mouth[shape] = rest + ((mouth[shape] ?? rest) - rest) * Math.exp(-dt / 60); // relaxes after her last word, or when she is cut off
      const done = !speech && Math.abs(mouth[shape] - rest) < 0.01;
      Object.assign(head.mtAvatar[shape], { realtime: done ? null : Math.min(0.9, mouth[shape]), needsUpdate: true });
      if (done) delete mouth[shape];
    }
  };

  try {
    await head.showAvatar({ url: file, body: "F", avatarMood: "wary", lipsyncLang: "en", baseline: both("eyeBlink", 0) });
  } finally { URL.revokeObjectURL(file); }
  // Head and shoulders, whatever the shape of the space. Her model ends below the chest, so that may never show.
  const frame = () => {
    const tall = 0.59, middle = 1.70 - tall / 2; // metres
    const away = tall / 2 / Math.tan(head.camera.fov / 2 * Math.PI / 180);
    head.cameraClock = null;
    head.controls.target.set(0, middle, 0);
    head.camera.position.set(0, middle - away * 0.03, away); // from slightly below, level with her eyes
    head.onResize();
  };
  new ResizeObserver(frame).observe(place);
  frame();
  head.scene.environmentIntensity = 0.55;
  head.armature.traverse((o) => {
    const shapes = o.morphTargetDictionary;
    for (const side of ["Left", "Right"]) if (shapes && `eyeBlink${side}_half` in shapes)
      lids.push({ moved: o.morphTargetInfluences, blink: shapes[`eyeBlink${side}`], closed: shapes.eyesClosed, half: shapes[`eyeBlink${side}_half`], side, shapes });
    // The clear front of the eye only adds a glint of light.
    if (o.name === "cornea") o.material = new THREE.MeshStandardMaterial({ color: 0, roughness: 0.08, blending: THREE.AdditiveBlending, transparent: true, depthWrite: false });
  });

  head.renderer.domElement.addEventListener("webglcontextlost", () => { head.stop(); onLost(); });
  const pace = await frameTime();
  if (pace > SLOWEST_FRAME_MS) { head.dispose(); throw new Error(`This computer draws her too slowly (${Math.round(pace)} ms a picture)`); }
  head.stop();

  return {
    head, mouth, // for tests
    wake() { head.start(); },
    rest() { speech = null; head.stop(); },
    mood(name) { if (FACES[name] && name !== mood) head.setMood(mood = name); },
    // clock: how far into the line she is, in milliseconds, as the student hears it.
    speak(curves, clock) {
      speech = curves ? { curves, clock } : null;
      head.isSpeaking = true;
      head.stateName = "speaking";
      head.lookAtCamera(500);
    },
    hush() {
      speech = null;
      head.isSpeaking = false;
      head.stateName = "idle";
    },
    attend() { head.makeEyeContact(4000); }, // looks at the student while they talk
  };
}

// The usual time between pictures. Browsers stop drawing pages nobody is looking at, so this waits until it is seen.
function frameTime() {
  return new Promise((resolve) => {
    const gaps = [];
    let last = null;
    const tick = (now) => {
      if (last !== null && !document.hidden) gaps.push(now - last);
      last = document.hidden ? null : now;
      if (gaps.length < 24) requestAnimationFrame(tick);
      else resolve(gaps.slice(6).sort((a, b) => a - b)[9]);
    };
    requestAnimationFrame(tick);
  });
}
