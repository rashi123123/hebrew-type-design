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
function activeWeight(asset) { return asset.weights ? Number(el("weight").value) : asset.weight; }
function feedback() {
  requestId = newId();
  const selection = [...el("letters").querySelectorAll("input:checked")].map(i => i.value);
  const trait = selected("trait");
  el("intent").hidden = !trait;
  const text = el("word").value;
  const context = text.trim() ? {text, size_px:Number(el("size").value),
    weight:activeWeight(model.assets[selected("choice")]), kerning:el("kern").checked} : undefined;
  el("payload").value = JSON.stringify({v:1,kind:"design_feedback",project:model.project,branch:model.branch,
    revision:model.head,proof:model.proof,direction:selected("choice"),selection,
    context,
    changes:trait ? [{trait,intent:selected("intent")}] : [],note:el("note").value,request_id:requestId},null,2);
  el("status").textContent = "";
}
function letters() {
  el("letters").replaceChildren();
  for (const ch of model.assets[selected("choice")].chars.trim()) {
    const label = document.createElement("label"), box = document.createElement("input");
    box.type="checkbox"; box.value=ch; box.onchange=feedback; label.title = codepoint(ch); label.append(box,displayChar(ch)); el("letters").append(label);
  }
  feedback();
}
const isFormat = ch => /[\u034F\u200C\u200D\u061C\u200E\u200F\u202A-\u202E\u2066-\u2069]/u.test(ch);
const visibleText = text => [...text].filter(ch => !isFormat(ch) && ch !== "\n");
const isSupported = (text, asset) => visibleText(text).every(ch => asset.chars.includes(ch));
const codepoint = ch => "U+" + ch.codePointAt(0).toString(16).toUpperCase().padStart(4, "0");
const displayChar = ch => /\p{Mark}/u.test(ch) ? "◌" + ch : ch;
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

function metricLine(x1, y1, x2, y2) {
  return svgElement("line", {class:"metric-line", x1, y1, x2, y2, "vector-effect":"non-scaling-stroke"});
}

function glyphAdvance(geometry, letter, weight) {
  const advances = geometry.glyphs[letter].advance;
  const hi = geometry.weights.findIndex(value => value >= weight);
  if (hi <= 0) return advances[hi === 0 ? 0 : advances.length - 1];
  const fraction = (weight - geometry.weights[hi-1]) / (geometry.weights[hi] - geometry.weights[hi-1]);
  return advances[hi-1] + fraction * (advances[hi] - advances[hi-1]);
}

function drawCurves(panel, contours, box, letter, metrics) {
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
  if (metrics) {
    const [x, y, width, height] = box;
    for (const h of [metrics.ascent, 0, metrics.descent]) group.append(metricLine(x,h,x+width,h));
    for (const v of [0,metrics.advance]) group.append(metricLine(v,-y,v,-y-height));
  }
  group.append(svgElement("path", {class:"curve-ink",d:path.join(""),"vector-effect":"non-scaling-stroke"}));
  if (el("bezier").checked) group.append(
    svgElement("path", {class:"curve-handles",d:handles.join(""),"vector-effect":"non-scaling-stroke"}),dots);
  svg.append(group);
  panel.replaceChildren(svg);
  if (metrics) {
    const legend = document.createElement("p");
    legend.textContent = `עלייה ${metrics.ascent} · בסיס 0 · ירידה ${metrics.descent} · רוחב התקדמות ${Math.round(metrics.advance)} יחידות`;
    panel.append(legend);
  }
}

function showCurves() {
  const assets = Object.values(model.assets);
  const word = [...el("word").value];
  const supported = Object.entries(model.assets).every(([key,asset]) =>
    loadState[key] === "loaded" && isSupported(word, asset) && asset.bezier.weights.includes(activeWeight(asset)));
  const chars = [...new Set(word)].filter(ch => assets.every(asset => asset.bezier.glyphs[ch]));
  const visible = (el("bezier").checked || el("guides").checked) && supported && chars.length > 0;
  el("curveTools").hidden = !visible;
  document.querySelector(".curve-key").hidden = !el("bezier").checked;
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
  const drawings = panels.map(panel => {
    const asset = model.assets[panel.closest("article").querySelector(".sample").dataset.dir];
    return glyphContours(asset.bezier, letter, activeWeight(asset));
  });
  let left = Infinity, right = -Infinity, bottom = Infinity, top = -Infinity;
  for (const contours of drawings) for (const contour of contours) for (const p of contour) {
    left = Math.min(left,p.x); right = Math.max(right,p.x);
    bottom = Math.min(bottom,p.y); top = Math.max(top,p.y);
  }
  const metrics = assets.map(asset => {
    const geometry = asset.bezier;
    return {ascent:geometry.ascent, descent:geometry.descent,
      advance:glyphAdvance(geometry, letter, activeWeight(asset))};
  });
  if (el("guides").checked) {
    left = Math.min(left, 0);
    for (const m of metrics) {
      top = Math.max(top, m.ascent); bottom = Math.min(bottom, m.descent);
      right = Math.max(right, m.advance);
    }
  }
  const pad = Math.max(12,(right-left)*.08,(top-bottom)*.08);
  const box = [left-pad,-top-pad,right-left+2*pad,top-bottom+2*pad];
  panels.forEach((panel,i) => drawCurves(panel,drawings[i],box,letter,el("guides").checked ? metrics[i] : null));
}
el("curveLetters").onchange = showCurves;

function option(select, value, label) {
  const o = document.createElement("option");
  o.value = value; o.textContent = label; select.append(o);
}

function fillReadingCases() {
  const assets = Object.values(model.assets);
  option(el("reading"), "", "בחירת טקסט");
  const texts = [...model.words];
  if (!model.partial) texts.push("אור דק עבר בין העלים. הרוח נחה לרגע ושבה אל הגן.",
    "שער B12 (קומה 3)", "שָׁלוֹם בַּבַּיִת");
  for (const text of new Set(texts)) if (assets.every(a => isSupported(text, a))) {
    option(el("reading"), text, text);
  }
  const cases = Object.keys(assets[0].layout.cases).filter(w => assets.every(a => a.layout.cases[w]));
  for (const word of cases) option(el("layoutCase"), word, word);
  el("layoutLabel").hidden = cases.length === 0;
  el("parameterLabel").hidden = !assets.some(a => Object.keys(a.parameters || {}).length);
}

// Rectangles use the shaped advances and offsets from the recorded font binary.
// An intersection of glyph bounds is a place to inspect, not a conclusion about ink.
function showLayout(panel, asset, key) {
  panel.hidden = !el("layout").checked;
  if (panel.hidden) return;
  const word = el("word").value;
  const weight = activeWeight(asset), size = Number(el("size").value);
  const kern = el("kern").checked ? "on" : "off";
  const location = asset.layout.states[String(weight)];
  const run = location?.cases[word]?.[kern];
  if (loadState[key] !== "loaded" || !isSupported(word, asset) || !run) {
    const reason = asset.layout.unmeasured[word] ? "מנוע ICU מקומי לא היה זמין למדידת הטקסט המעורב." :
      "בחרו טקסט שנמדד ומשקל מן המשקלים שנמדדו: " + Object.keys(asset.layout.states).join(", ");
    panel.textContent = "אין מדידה תואמת לתצוגה. " + reason;
    panel.removeAttribute("data-measurement"); return;
  }
  const selection = {artifact:asset.hash, text:word, css_size_px:size, weight, kerning:el("kern").checked, engine:run.engine};
  panel.dataset.measurement = JSON.stringify(selection);
  const bounds = run.glyphs.map(g => g.box).filter(Boolean);
  if (!bounds.length) { panel.hidden = true; return; }
  const left = Math.min(0,...bounds.map(b => b[0]));
  const right = Math.max(run.advance,...bounds.map(b => b[2]));
  const bottom = Math.min(0,...bounds.map(b => b[1]));
  const top = Math.max(0,...bounds.map(b => b[3]));
  const pad = asset.bezier.upm * .06;
  const svg = svgElement("svg", {viewBox:[left-pad,-top-pad,right-left+2*pad,top-bottom+2*pad].join(" "),
    role:"img","aria-label":"מיקום הגליפים במילה " + word});
  const group = svgElement("g", {transform:"scale(1,-1)"});
  group.append(metricLine(left, 0, right, 0));
  function box(coords, style) {
    const [x,y,r,t] = coords;
    group.append(svgElement("rect", {class:style, x,y,width:r-x,height:t-y,"vector-effect":"non-scaling-stroke"}));
  }
  for (const g of run.glyphs) {
    const [x,y] = g.origin;
    group.append(svgElement("path", {class:"placed-ink",d:location.paths[g.name],transform:`translate(${x} ${y})`}));
    if (g.mark && g.box) box(g.box, "mark-box");
  }
  for (const collision of run.overlaps) {
    box(collision.box, "overlap-box");
    if (collision.ink_sample) {
      const [cx,cy] = collision.ink_sample;
      group.append(svgElement("circle",{class:"ink-witness",cx,cy,r:asset.bezier.upm*.012}));
    }
  }
  // Match the live font scale before applying scroll/viewport clipping.
  svg.setAttribute("width",(right-left+2*pad)*size/asset.bezier.upm);
  svg.setAttribute("height",(top-bottom+2*pad)*size/asset.bezier.upm);
  const label = document.createElement("p");
  label.textContent = `״${word}״ · משקל מדידה ${weight} · ${size}px · קרנינג ${kern === "on" ? "פעיל" : "כבוי"} · ${run.engine} · רוחב ${run.advance} יחידות · חפיפות תיבות: ${run.overlaps.length} · מגעי דיו שנדגמו: ${run.overlaps.filter(o => o.ink_sample).length}`;
  svg.append(group);
  panel.replaceChildren(svg,label);
  if (run.visual_gaps?.length) {
    const {indices, gap_fu} = run.visual_gaps.reduce((a,b) => a.gap_fu <= b.gap_fu ? a : b);
    const pair = indices.map(i => asset.layout.characters[run.glyphs[i].name] || run.glyphs[i].name);
    const spacing = document.createElement("p");
    spacing.textContent = `השפעת הקרנינג על רוחב המילה: ${run.kerning_delta_fu} יחידות. המרווח הקטן בין תיבות שכנות: ${gap_fu} יחידות, בין ${pair[0]} ל־${pair[1]}.`;
    panel.append(spacing);
  }
  const annotate = document.createElement("button");
  annotate.type = "button"; annotate.textContent = "משוב על המקרה הנמדד";
  annotate.onclick = () => {
    select("choice",key);
    if (el("page") && selected("page")) select("page",key);
    displayCards(); letters();
    const indices = run.overlaps.flatMap(o => o.indices);
    const chars = indices.length ? indices.map(i => asset.layout.characters[run.glyphs[i].name]) : [...word];
    for (const box of el("letters").querySelectorAll("input")) box.checked = chars.includes(box.value);
    select("trait", indices.length ? "mark_clearance" : "spacing");
    el("word").value = word;
    show(); el("note").focus();
  };
  panel.append(annotate);
}

function showParameters(panel, asset) {
  const studies = asset.parameters || {};
  panel.hidden = !el("parameters").checked || !Object.keys(studies).length;
  if (panel.hidden || panel.childElementCount) return;
  function picker(labelText) {
    const label = document.createElement("label"), select = document.createElement("select");
    label.append(labelText,select); panel.append(label); return select;
  }
  const token = picker("פרמטר בציור"), letter = picker("אות"), value = picker("ערך ביחידות פונט");
  for (const name of Object.keys(studies)) option(token,name,name);
  const svg = svgElement("svg", {role:"img"});
  panel.append(svg);
  function draw() {
    const variants = studies[token.value].variants;
    const ch = letter.value;
    const [path,advance] = variants[value.selectedIndex].glyphs[ch];
    const samples = variants.map(v => v.glyphs[ch]);
    const boxes = samples.map(s => s[2]).filter(Boolean);
    const lo = Math.min(0,...boxes.map(b => b[0])), hi = Math.max(1,...samples.map(s => s[1]),...boxes.map(b => b[2]));
    const bottom = Math.min(0,...boxes.map(b => b[1])), top = Math.max(1,...boxes.map(b => b[3]));
    const pad = 60;
    svg.setAttribute("viewBox", [lo-pad,-top-pad,hi-lo+2*pad,top-bottom+2*pad].join(" "));
    svg.setAttribute("aria-label",`האות ${ch}, פרמטר ${token.value}, ערך ${value.value}`);
    const group = svgElement("g",{transform:"scale(1,-1)"});
    group.append(metricLine(0,bottom-pad,0,top+pad),metricLine(advance,bottom-pad,advance,top+pad),
      svgElement("path",{class:"placed-ink",d:path}));
    svg.replaceChildren(group);
  }
  function populate() {
    const study = studies[token.value], current = letter.value;
    letter.replaceChildren(); value.replaceChildren();
    for (const ch of Object.keys(study.variants[0].glyphs)) option(letter,ch,ch);
    if ([...letter.options].some(o => o.value === current)) letter.value = current;
    for (const v of study.variants) option(value,String(v.value),v.value === study.default ? v.value + " (בציור)" : String(v.value));
    value.value = String(study.default);
    draw();
  }
  token.onchange = populate; letter.onchange = draw; value.onchange = draw;
  populate();
}

function show() {
  const word = el("word").value;
  const missing = new Set();
  const axis=Object.values(model.assets).find(a => a.weights)?.weights;
  el("weightLabel").hidden=!axis;
  if(axis){ el("weight").min=axis[0];el("weight").max=axis[1];el("weightValue").textContent=el("weight").value; }
  el("proof").classList.toggle("paper", selected("theme") === "light");
  document.querySelectorAll(".sample").forEach(sample => {
    const asset = model.assets[sample.dataset.dir];
    const key = sample.dataset.dir;
    const ready = loadState[key] === "loaded", card = sample.closest("article");
    card.dataset.fontState = loadState[key];
    const status = card.querySelector(".font-status");
    const diagnostic = asset.blocks.map(f => f.rule_id + " " + f.scope).join(" · ");
    const noNative = asset.layout.unmeasured[word] || !asset.layout.local_bidi_available;
    status.textContent = (ready ? (noNative ? "הדפדפן מעמד את הטקסט. מדידת ICU אינה זמינה. " : "") :
      loadState[key] === "error" ? "פונט הפרויקט לא נטען או שגיבובו לא אומת. הטקסט הוסתר כדי למנוע שימוש בפונט חלופי. " :
      "בודקים את טעינת פונט הפרויקט. ") + diagnostic;
    const absent = visibleText(word).filter(ch => !asset.chars.includes(ch));
    absent.forEach(ch => missing.add(ch));
    sample.textContent = !ready || absent.length ? "" : word;
    sample.dir="auto";
    sample.style.fontSize=el("size").value+"px";
    const target = sample.closest("article").querySelector(".target");
    target.replaceChildren();
    sample.style.fontKerning = target.style.fontKerning = el("kern").checked ? "normal" : "none";
    showLayout(card.querySelector(".layout-panel"), asset, sample.dataset.dir);
    showParameters(card.querySelector(".parameter-panel"), asset);
    sample.style.fontWeight=target.style.fontWeight=activeWeight(asset);
    for (const size of model.sizes) {
      const line = document.createElement("div");
      const caption = document.createElement("small");
      caption.textContent = size + " px";
      const text = document.createElement("span");
      text.style.fontSize = size + "px";
      text.dir = sample.dir;
      text.textContent = ready ? model.words.filter(w=>isSupported(w,asset)).join("  ") : "";
      line.append(caption, text);
      target.append(line);
    }
  });
  el("missing").textContent = missing.size ? "חסרים באחד הכיוונים: "+[...missing].join(" · ") : "";
  showCurves();
  el("px").textContent=el("size").value+" px";
  el("caseLabel").hidden = !el("layout").checked;
  el("layoutCase").value = word;
  invalidateReceipt();
  feedback();
}
el("reading").onchange = () => {
  if (el("reading").value) el("word").value = el("reading").value;
  show();
};
el("layoutCase").onchange = () => {el("word").value = el("layoutCase").value; show();};
["word","size","bezier","weight","theme","guides","kern","layout","parameters"].forEach(id => el(id).oninput=show);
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
  invalidateReceipt();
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
  invalidateReceipt();
  if (page && selected("page")) select("page", selected("choice"));
  displayCards();
  letters();
};
const loadState = Object.fromEntries(Object.keys(model.assets).map(k => [k, "loading"]));
let receiptVersion = 0;
function invalidateReceipt() {
  receiptVersion++;
  el("receipt").hidden = el("witness").hidden = true;
  el("receipt").value = ""; el("receiptStatus").textContent = "";
}
async function captureReceipt() {
  invalidateReceipt();
  const version = receiptVersion, key = selected("choice"), asset = model.assets[key];
  const sample = [...document.querySelectorAll(".sample")].find(n => n.dataset.dir === key);
  const text = sample.textContent;
  const error = m => el("receiptStatus").textContent = m;
  if (loadState[key] !== "loaded" || !text || text.includes("\n") || !sample.getClientRects().length)
    return error("לתיעוד בחרו שורה גלויה שהפונט שלה נטען בשלמותו.");
  const css = getComputedStyle(sample), size = Number.parseFloat(css.fontSize), dpr = window.devicePixelRatio;
  const canvas = el("witness"), context = canvas.getContext("2d");
  function configure() {
    context.font = css.fontWeight + " " + size + "px f" + key;
    context.direction = css.direction; context.textAlign = "left"; context.textBaseline = "alphabetic";
    if ("fontKerning" in context) context.fontKerning = css.fontKerning;
  }
  const native = "fontKerning" in context;
  const weight = activeWeight(asset), location = asset.layout.states[String(weight)];
  const layout = location?.cases[text]?.[el("kern").checked ? "on" : "off"];
  if (!native && !layout) return error("הדפדפן אינו חושף את הגדרת הקרנינג. בחרו טקסט ומשקל עם מדידה מקומית.");
  const method = native ? "browser_native_canvas_witness" : "harfbuzz_outline_canvas_witness";
  configure();
  let m;
  if (native) m = context.measureText(text);
  else {
    const scale = size/asset.bezier.upm;
    const boxes = layout.glyphs.map(g=>g.box).filter(Boolean);
    m = {width:layout.advance*scale, actualBoundingBoxLeft:-Math.min(0,...boxes.map(b=>b[0]))*scale,
      actualBoundingBoxRight:Math.max(layout.advance,...boxes.map(b=>b[2]))*scale,
      actualBoundingBoxAscent:Math.max(0,...boxes.map(b=>b[3]))*scale,
      actualBoundingBoxDescent:-Math.min(0,...boxes.map(b=>b[1]))*scale};
  }
  const left = Math.max(0,Math.ceil(m.actualBoundingBoxLeft)) + 2;
  const baseline = Math.max(0,Math.ceil(m.actualBoundingBoxAscent)) + 2;
  const width = left + Math.ceil(Math.max(m.width,m.actualBoundingBoxRight)) + 2;
  const height = baseline + Math.max(0,Math.ceil(m.actualBoundingBoxDescent)) + 2;
  if (width*dpr > 8192 || height*dpr > 4096) return error("השורה ארוכה מדי לתיעוד. קצרו את הטקסט.");
  canvas.width = Math.ceil(width*dpr); canvas.height = Math.ceil(height*dpr);
  canvas.style.width = width+"px"; canvas.style.height = height+"px";
  configure(); context.scale(dpr,dpr);
  const paper = selected("theme")==="light";
  context.fillStyle = paper ? "#fffdf9" : "#0a0a0a"; context.fillRect(0,0,width,height);
  context.fillStyle = css.color;
  if (native) context.fillText(text,left,baseline);
  else {
    context.translate(left,baseline); context.scale(size/asset.bezier.upm,-size/asset.bezier.upm);
    for (const g of layout.glyphs) {
      context.save(); context.translate(...g.origin); context.fill(new Path2D(location.paths[g.name])); context.restore();
    }
  }
  const pixels = context.getImageData(0,0,canvas.width,canvas.height);
  let pixelHash = null;
  if (crypto.subtle) {
    const digest = await crypto.subtle.digest("SHA-256",pixels.data);
    pixelHash = [...new Uint8Array(digest)].map(n=>n.toString(16).padStart(2,"0")).join("");
  }
  if (version !== receiptVersion) return;
  const receipt = {kind:method, proof:model.proof, revision:model.head,
    direction:key, artifact_sha256:asset.hash, format:asset.format, face_status:loadState[key],
    text, source_sha256_verified:true, css_size_px:size, weight:Number(css.fontWeight), kerning:css.fontKerning, bidi:css.direction,
    css_color:css.color, background:paper ? "#fffdf9" : "#0a0a0a", device_pixel_ratio:dpr,
    viewport_css_px:[innerWidth,innerHeight], pixel_dimensions:[canvas.width,canvas.height],
    css_dimensions:[width,height], zoom:window.visualViewport?.scale || 1, renderer:navigator.userAgent,
    pixels:"RGBA8 canvas", pixel_sha256:pixelHash};
  el("receipt").value = JSON.stringify(receipt,null,2);
  el("receipt").hidden = canvas.hidden = false;
  el("receiptStatus").textContent = native ? "רסטר מקומי של השורה ממנוע הטקסט של הדפדפן." :
    "מנוע הרסטר אינו חושף בקרת קרנינג. התמונה נבנתה ממיקומי HarfBuzz ומקווי המתאר של הפונט.";
}
el("capture").onclick = () => captureReceipt().catch(()=>{el("receiptStatus").textContent="תיעוד הרסטר נכשל.";});
window.addEventListener("resize", invalidateReceipt);
if (model.purpose === "diagnostic") {
  el("feedback").hidden = true;
  document.querySelector('a[href="#feedback"]').hidden = true;
}
async function loadFonts() {
  await Promise.all(Object.keys(model.assets).map(async key => {
    try {
      const alias = "f" + key;
      const face = [...document.fonts].find(f => f.family.replace(/["']/g,"") === alias);
      const rule = [...document.styleSheets].flatMap(sheet=>[...sheet.cssRules]).find(rule =>
        rule.type === CSSRule.FONT_FACE_RULE && rule.style.fontFamily.replace(/["']/g,"") === alias);
      const match = rule?.style.getPropertyValue("src").match(/base64,([A-Za-z0-9+/=]+)/);
      if (!match || !crypto.subtle) throw Error();
      const bytes = Uint8Array.from(atob(match[1]), c=>c.charCodeAt(0));
      const digest = await crypto.subtle.digest("SHA-256", bytes);
      const hex = [...new Uint8Array(digest)].map(n=>n.toString(16).padStart(2,"0")).join("");
      if (hex !== model.assets[key].hash) throw Error();
      if (!face) throw Error();
      await face.load();
      loadState[key] = face.status === "loaded" ? "loaded" : "error";
    } catch { loadState[key] = "error"; }
  }));
  show();
}
if (matchMedia("(max-width: 40rem)").matches) el("size").value = 36;
fillReadingCases();
displayCards();
show();
letters();
loadFonts();
