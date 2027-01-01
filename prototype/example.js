"use strict";

const page = document.getElementById(location.search.slice(1));
const template = page instanceof HTMLTemplateElement ? page : document.getElementById("coast");
document.querySelector("main").append(template.content);
document.title = document.querySelector("h1").textContent;
document.body.dataset.page = template.id;

const tone = document.getElementById("tone");
if (tone) {
  let audio;
  tone.addEventListener("click", async () => {
    const error = document.getElementById("error");
    error.textContent = "";
    tone.disabled = true;
    try {
      if (!audio) {
        audio = new AudioContext();
        const oscillator = audio.createOscillator();
        const gain = audio.createGain();
        oscillator.frequency.value = 330;
        gain.gain.value = 0.02;
        oscillator.connect(gain).connect(audio.destination);
        oscillator.start();
        await audio.resume();
      } else if (audio.state === "running") {
        await audio.suspend();
      } else {
        await audio.resume();
      }
      tone.textContent = audio.state === "running" ? "Pause test tone" : "Play test tone";
    } catch {
      error.textContent = "Check your audio settings and try again.";
    } finally {
      tone.disabled = false;
    }
  });
}
