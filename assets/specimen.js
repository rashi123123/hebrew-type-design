"use strict";
const el = id => document.getElementById(id);
const model = JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(document.body.dataset.model), c => c.charCodeAt(0))));
function selected(name) {
  return el(name).querySelector(":checked").value;
}
function select(name, value) {
  const radio = [...el(name).querySelectorAll("input")].find(item => item.value === value);
  if (radio) radio.checked = true;
}
let requestId;
function newId() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), x => x.toString(16).padStart(2,"0")).join("");
}
function feedback() {
  requestId = newId();
  const selection = [...el("letters").querySelectorAll("input:checked")].map(i => i.value);
  const trait = selected("trait");
  el("intent").hidden = !trait;
  el("payload").value = JSON.stringify({v:1,kind:"design_feedback",project:model.project,branch:model.branch,
    revision:model.head,proof:model.proof,direction:selected("choice"),selection,
    changes:trait ? [{trait,intent:selected("intent")}] : [],note:el("note").value,request_id:requestId},null,2);
  el("status").textContent = "";
}
function letters() {
  el("letters").replaceChildren();
  for (const ch of model.assets[selected("choice")].chars.trim()) {
    const label = document.createElement("label"), box = document.createElement("input");
    box.type="checkbox"; box.value=ch; box.onchange=feedback; label.append(box,ch); el("letters").append(label);
  }
  feedback();
}
function svgElement(tag, attributes = {}) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  return node;
}

// A one-axis production family interpolates piecewise between its actual masters.
function glyphContours(geometry, letter, weight) {
  const glyph = geometry.glyphs[letter];
  const {weights} = geometry;
  const upper = weights.findIndex(w => w >= weight);
  const hi = upper < 0 ? weights.length - 1 : upper;
  const lo = Math.max(0, hi - 1);
  const t = hi === lo ? 0 : Math.min(1, (weight - weights[lo]) / (weights[hi] - weights[lo]));
  const at = i => glyph.xy[lo][i] + t * (glyph.xy[hi][i] - glyph.xy[lo][i]);
  let start = 0;
  return glyph.ends.map(end => {
    const contour = [];
    for (; start <= end; start++) contour.push({x:at(2*start), y:at(2*start+1), on:glyph.on[start]});
    return contour;
  });
}

function drawCurves(panel, contours, box, letter) {
  const svg = svgElement("svg", {viewBox:box.join(" "), role:"img", "aria-label":"מבנה האות " + letter});
  const group = svgElement("g", {transform:"scale(1,-1)"});
  const dots = svgElement("g");
  const path = [], handles = [];
  const xy = p => p.x + " " + p.y;
  const radius = Math.max(box[2],box[3]) / 150;
  for (const contour of contours) {
    const expanded = [];
    for (const [index, point] of contour.entries()) {
      const next = contour[(index+1) % contour.length];
      expanded.push(point);
      if (!point.on && !next.on) {
        expanded.push({x:(point.x+next.x)/2, y:(point.y+next.y)/2, on:true});
      }
      dots.append(point.on
        ? svgElement("rect", {class:"curve-anchor",x:point.x-radius,y:point.y-radius,width:2*radius,height:2*radius})
        : svgElement("circle", {class:"curve-control",cx:point.x,cy:point.y,r:radius}));
    }
    const first = expanded.findIndex(p => p.on);
    const loop = [...expanded.slice(first), ...expanded.slice(0,first)];
    loop.push(loop[0]);
    path.push("M" + xy(loop[0]));
    for (let i=1; i<loop.length; i++) {
      if (loop[i].on) {
        path.push("L" + xy(loop[i]));
      } else {
        const prev = loop[i-1], control = loop[i], end = loop[++i];
        path.push("Q" + xy(control) + " " + xy(end));
        handles.push("M" + xy(prev) + "L" + xy(control) + "L" + xy(end));
      }
    }
    path.push("Z");
  }
  group.append(svgElement("path", {class:"curve-ink",d:path.join(""),"vector-effect":"non-scaling-stroke"}),
    svgElement("path", {class:"curve-handles",d:handles.join(""),"vector-effect":"non-scaling-stroke"}),dots);
  svg.append(group);
  panel.replaceChildren(svg);
}

function showCurves() {
  const assets = Object.values(model.assets);
  const word = [...el("word").value];
  const supported = assets.every(asset => word.every(ch => asset.chars.includes(ch)));
  const chars = [...new Set(word)].filter(ch => assets.every(asset => asset.bezier.glyphs[ch]));
  const visible = el("bezier").checked && supported && chars.length > 0;
  el("curveTools").hidden = !visible;
  const panels = [...document.querySelectorAll(".curve-panel")];
  for (const panel of panels) panel.hidden = !visible;
  if (!visible) return;
  const picker = el("curveLetters");
  if (picker.dataset.chars !== chars.join("")) {
    const previous = picker.querySelector(":checked")?.value;
    const chosen = chars.includes(previous) ? previous : chars[0];
    picker.replaceChildren();
    for (const ch of chars) {
      const label = document.createElement("label"), input = document.createElement("input");
      const caption = document.createElement("span");
      input.type = "radio"; input.name = "curveLetter"; input.value = ch; input.checked = ch === chosen;
      caption.textContent = /\p{Mark}/u.test(ch) ? "◌" + ch : ch;
      label.append(input,caption); picker.append(label);
    }
    picker.dataset.chars = chars.join("");
  }
  const letter = picker.querySelector(":checked").value;
  const drawings = panels.map(panel => glyphContours(
    model.assets[panel.closest("article").querySelector(".sample").dataset.dir].bezier, letter, Number(el("weight").value)));
  let left = Infinity, right = -Infinity, bottom = Infinity, top = -Infinity;
  for (const contours of drawings) for (const contour of contours) for (const p of contour) {
    left = Math.min(left,p.x); right = Math.max(right,p.x);
    bottom = Math.min(bottom,p.y); top = Math.max(top,p.y);
  }
  const pad = Math.max(12,(right-left)*.08,(top-bottom)*.08);
  const box = [left-pad,-top-pad,right-left+2*pad,top-bottom+2*pad];
  panels.forEach((panel,i) => drawCurves(panel,drawings[i],box,letter));
}
el("curveLetters").onchange = showCurves;

function show() {
  const word = el("word").value;
  const missing = new Set();
  const axis=Object.values(model.assets).find(a => a.weights)?.weights;
  el("weightLabel").hidden=!axis;
  if(axis){ el("weight").min=axis[0];el("weight").max=axis[1];el("weightValue").textContent=el("weight").value; }
  el("proof").classList.toggle("paper", selected("theme") === "light");
  document.querySelectorAll(".sample").forEach(sample => {
    const chars = model.assets[sample.dataset.dir].chars;
    const absent = [...word].filter(ch => !chars.includes(ch));
    absent.forEach(ch => missing.add(ch));
    sample.textContent = absent.length ? "" : word;
    sample.dir="auto";
    sample.style.fontSize=el("size").value+"px";
    const target = sample.closest("article").querySelector(".target");
    target.replaceChildren();
    sample.style.fontWeight=target.style.fontWeight=el("weight").value;
    for (const size of model.sizes) {
      const line = document.createElement("div");
      const caption = document.createElement("small");
      caption.textContent = size + " px";
      const text = document.createElement("span");
      text.style.fontSize = size + "px";
      text.dir = sample.dir;
      text.textContent = model.words.join("  ");
      line.append(caption, text);
      target.append(line);
    }
  });
  el("missing").textContent = missing.size ? "חסרים באחד הכיוונים: "+[...missing].join(" · ") : "";
  showCurves();
  el("px").textContent=el("size").value+" px";
}
["word","size","bezier","weight","theme"].forEach(id => el(id).oninput=show);
["trait","intent","note"].forEach(id => el(id).oninput=feedback);
el("copy").onclick=async () => {
  try { await navigator.clipboard.writeText(el("payload").value); el("status").textContent="המשוב הועתק"; }
  catch { el("preview").open = true; el("payload").focus(); el("payload").select(); el("status").textContent="הטקסט מסומן. אפשר להעתיק ידנית ולהדביק בצ׳אט."; }
};
for(const panel of document.querySelectorAll("article")){
  const atlas=panel.querySelector(".atlas");
  if(!atlas) continue;
  const chars=model.assets[panel.querySelector(".sample").dataset.dir].chars;
  for(const ch of [...chars].filter(ch=>ch!==" ")){
    const item=document.createElement("span");
    item.textContent=/\p{Mark}/u.test(ch) && chars.includes("ב") ? "ב"+ch : ch;
    item.title="U+"+ch.codePointAt(0).toString(16).toUpperCase();
    atlas.append(item);
  }
}
const cards = [...document.querySelectorAll(".cards article")];
const page = el("page");
function displayCards() {
  const focused = page ? selected("page") : "";
  for (const card of cards) {
    card.hidden = Boolean(focused && card.querySelector(".sample").dataset.dir !== focused);
  }
  document.querySelector(".cards").classList.toggle("compare", !focused && cards.length > 1);
  el("viewTitle").textContent = !focused && cards.length > 1 ? "השוואת כיוונים"
    : cards.find(card => !card.hidden).querySelector("h3").textContent;
}
if (page) page.onchange = () => {
  const focused = selected("page");
  if (focused && selected("choice") !== focused) {
    select("choice", focused);
    letters();
  }
  displayCards();
};
el("choice").onchange = () => {
  if (page && selected("page")) select("page", selected("choice"));
  displayCards();
  letters();
};
if (matchMedia("(max-width: 40rem)").matches) el("size").value = 36;
displayCards();
show();
letters();
