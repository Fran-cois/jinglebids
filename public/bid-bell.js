import { api } from "./market-api.js";

function bidConfirmation(logo) {
  let audio;
  return {
    prepareSound() {
      try {
        audio ??= new AudioContext();
        if (audio.state !== "running") return audio.resume().catch(() => {});
      } catch {
        // The visual confirmation also works when audio is unavailable.
      }
    },
    play() {
      if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
        logo.animate([
          {transform: "rotate(0)"},
          {transform: "rotate(-15deg)", offset: 0.18},
          {transform: "rotate(12deg)", offset: 0.37},
          {transform: "rotate(-7deg)", offset: 0.56},
          {transform: "rotate(4deg)", offset: 0.75},
          {transform: "rotate(0)"}
        ], {duration: 520, easing: "ease-out"});
      }
      if (audio?.state !== "running") return;
      const start = audio.currentTime;
      const notes = [
        {frequency: 880, delay: 0, volume: 0.12},
        {frequency: 1760, delay: 0, volume: 0.035},
        {frequency: 1318.51, delay: 0.09, volume: 0.08},
        {frequency: 2637.02, delay: 0.09, volume: 0.025}
      ];
      for (const {frequency, delay, volume} of notes) {
        const time = start + delay;
        const tone = audio.createOscillator();
        const envelope = audio.createGain();
        tone.frequency.value = frequency;
        envelope.gain.setValueAtTime(0.001, time);
        envelope.gain.exponentialRampToValueAtTime(volume, time + 0.008);
        envelope.gain.exponentialRampToValueAtTime(0.001, time + 0.24);
        tone.connect(envelope).connect(audio.destination);
        tone.start(time);
        tone.stop(time + 0.25);
        tone.addEventListener("ended", () => envelope.disconnect(), {once: true});
      }
    }
  };
}

const brand = document.querySelector(".wordmark, .brand");
const bell = bidConfirmation(brand.querySelector("img"));
let cursor;
let fetching = false;

async function checkBids() {
  if (document.hidden || fetching) return;
  fetching = true;
  try {
    const activity = await api(cursor === undefined ? "/api/bid-activity" : "/api/bid-activity?after=" + cursor);
    if (document.hidden) return;
    cursor = activity.cursor;
    if (activity.bidIds.length) bell.play();
  } catch {
    // Keep the cursor and retry on the next check.
  } finally {
    fetching = false;
  }
}

const ringOnce = new URLSearchParams(location.search).get("ring") === "1";
function enableBell() {
  if (navigator.userActivation?.isActive === false) return;
  document.removeEventListener("click", enableBell, true);
  document.removeEventListener("keydown", enableBell, true);
  const ready = bell.prepareSound();
  if (ringOnce) void Promise.resolve(ready).then(() => bell.play());
}

document.addEventListener("click", enableBell, true);
document.addEventListener("keydown", enableBell, true);
// Listen on the link so movement of the image cannot retrigger the bell.
brand.addEventListener("pointerenter", event => {
  if (event.pointerType !== "touch") bell.play();
});
document.addEventListener("visibilitychange", checkBids);
setInterval(checkBids, 3000);
void checkBids();
