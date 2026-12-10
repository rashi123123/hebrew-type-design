"use strict";
const node = id => document.getElementById(id);
const trials = [...document.querySelectorAll("[data-trial]")];
const studyId = document.querySelector("main").dataset.study;
let current = 0, started, choice;
const responses = [];
function show() {
  const trial = trials[current];
  trials.forEach((item,i) => item.hidden = i !== current);
  node("choose").replaceChildren(); choice = null;
  node("answer").value = "";
  node("writing").hidden = !trial || trial.dataset.task !== "transcribe";
  node("next").hidden = node("skip").hidden = !trial;
  node("status").textContent = trial ? `דגימה ${current + 1} מתוך ${trials.length}` : "הבדיקה הסתיימה. אפשר להוריד את התשובות.";
  node("prompt").textContent = !trial ? "" : trial.dataset.task === "compare" ?
    "באיזו דגימה קל יותר לקרוא את הטקסט בגודל הזה?" : "";
  if (trial?.dataset.task === "compare") {
    for (const value of [...trial.querySelectorAll("figcaption")].map(el => el.textContent).concat("tie")) {
      const label = document.createElement("label"), input = document.createElement("input");
      input.type = "radio"; input.name = "preference"; input.value = value;
      input.onchange = () => {choice = value;};
      label.append(input, value === "tie" ? "אין העדפה" : value); node("choose").append(label);
    }
  }
  started = performance.now();
}
node("next").onclick = () => {
  const trial = trials[current];
  const answer = trial.dataset.task === "transcribe" ? node("answer").value : choice;
  if (!answer?.trim()) {node("status").textContent = "יש להזין תשובה או לבחור בדילוג."; return;}
  responses.push({id:trial.dataset.trial, answer, elapsed_ms:Math.round(performance.now()-started),
    css_size_px:Number(trial.dataset.size), device_pixel_ratio:devicePixelRatio,
    viewport_css_px:[innerWidth, innerHeight], outlines_css_px:[...trial.querySelectorAll("svg")].map(svg => {
      const box = svg.getBoundingClientRect(); return [box.width, box.height];
    })});
  current++; show();
};
node("skip").onclick = () => {current++; show();};
node("export").onclick = () => {
  const bytes = JSON.stringify({version:1, study_id:studyId, responses}, null, 2);
  const url = URL.createObjectURL(new Blob([bytes], {type:"application/json"}));
  const a = document.createElement("a"); a.href = url; a.download = "reader-responses-" + studyId.slice(0,12) + ".json";
  document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 1500);
};
show();
