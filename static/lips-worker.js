// Works out her mouth movements away from the page, so nothing on screen has to wait for it.
import { soundsOf, guessTimes, mouthCurves } from "./lips.js";
import { timeSounds } from "./timing.js";

onmessage = ({ data: { id, text, sounds, samples, rate } }) => {
  let answer = { id };
  try {
    const parts = soundsOf(text, sounds);
    if (parts.length && samples) {
      const loudAt = timeSounds(parts, { getChannelData: () => samples, sampleRate: rate });
      answer = { id, curves: mouthCurves(parts, loudAt, samples.length / rate * 1000) };
    } else if (parts.length) {
      const { starts, length } = guessTimes(text, parts);
      answer = { id, starts, curves: mouthCurves(parts, () => 0.55, length) };
    }
  } catch (error) { console.warn("Her lips could not be worked out:", error); } // she still speaks
  postMessage(answer);
};
