"use strict";
// A comparison reads only JSON and raster projections. Never insert imported markup.
const $ = id => document.getElementById(id);
const views = ["angle", "plan", "side", "end", "base"];
const maps = [];
let view = "angle", focus = null;
const cards = ["A", "B"].map(letter => {
  const el = $("card").content.firstElementChild.cloneNode(true);
  $("decks").append(el);
  const get = selector => el.querySelector(selector);
  get("b").textContent = letter;
  get(".guide").setAttribute("aria-label", "Vessel map " + letter);
  get(".size").setAttribute("aria-label", "Tested size " + letter);
  get("input").setAttribute("aria-label", "Size slider " + letter);
  return {el, get, letter, index: 0, size: 0};
});
const positive = x => Number.isFinite(x) && x > 0;
const fraction = x => Number.isFinite(x) && x >= 0 && x <= 1 + 1e-7;
const hash = x => typeof x === "string" && /^[0-9a-f]{64}$/.test(x);
const number = id => id.slice(1).replace(/^0(?=\d\d$)/, "");
const percent = x => x == null ? "—" : x > 0 && x < .0005 ? "<0.1%" : (100*x).toFixed(1) + "%";
const scale = t => Number((100*t.scale).toFixed(3)) + "%";
const has = (obj, key) => Object.prototype.hasOwnProperty.call(obj, key);
const row = card => maps[card.index].r.trials[card.size];
const isHere = (trial, section) => has(trial.selected, section);
const current = (a, chosen) => a.setAttribute("aria-pressed", String(chosen));
const element = (type, text) => {
  const node = document.createElement(type);
  node.textContent = text;
  return node;
};
const assert = (ok, message) => {
  if (!ok) throw new Error(message || "The data or views in this map are incomplete.");
};
function raster(url) {
  assert(typeof url === "string" && /^data:image\/(?:webp|png|jpeg);base64,[a-zA-Z0-9+/]+=*$/.test(url),
    "A saved projection is missing or is not a raster image.");
}
function material(r) {
  // A legacy map can still provide positions even if it predates solid checks.
  const q = r.clay;
  if (!q || !has(r.reference, "self_crossing_mm") || r.reference.self_crossing_mm != null ||
      !q.guide_usable || q.total_mm3 == null) return null;
  const limits = q.margins ?? [];
  assert(positive(q.total_mm3) && Array.isArray(limits) && limits.length <= 100);
  limits.forEach((v, i) => {
    assert(Number.isFinite(v.margin_mm) && v.margin_mm >= 0 && positive(v.upper_mm3) &&
      (!i || v.margin_mm > limits[i-1].margin_mm), "Invalid scan distances in the saved study.");
  });
  assert(q.sizes.length === r.trials.length);
  for (const [i, t] of r.trials.entries()) {
    const flags = q.sizes[i];
    assert(positive(t.volume_mm3));
    const exceeds = limit => t.volume_mm3 > limit + 1e-8 * Math.max(1, t.volume_mm3, limit);
    assert(flags.exceeds_enclosures === exceeds(q.total_mm3) &&
      (!limits.length || (flags.exceeds_bands?.length === limits.length &&
        limits.every((v,j) => flags.exceeds_bands[j] === exceeds(v.upper_mm3)))),
      "Inconsistent material volumes in the saved study.");
  }
  return {total:q.total_mm3, limits, sizes:q.sizes};
}
function repeats(r, sections) {
  const checks = new Map();
  for (const [key, test] of Object.entries(r.stability ?? {})) {
    const index = Number(key), trial = r.trials[index];
    const count = test.repeats?.length ?? test.count;
    assert(trial && Number.isInteger(count) && count > 0 && count <= 100 && positive(test.radius_mm));
    let same = 0;
    for (const [id, members] of sections) {
      const part = test.groups[id], visible = isHere(trial,id);
      const n = visible ? count : 0;
      const {seen, returned, rms_mm: shifts, z_rms_mm: z} = part;
      assert(Number.isInteger(seen) && seen >= 0 && seen <= count &&
        Array.isArray(shifts) && shifts.length === n && Array.isArray(z) && z.length === n);
      const seenAt = shifts.filter(d => d != null);
      assert((!visible || seenAt.length === seen) && returned === seenAt.filter(d => d <= test.radius_mm).length);
      shifts.forEach((d,i) => assert(d === null ? z[i] === null :
        Number.isFinite(d) && Number.isFinite(z[i]) && z[i] >= 0 && d >= 0 && z[i] <= d + 1e-6));
      if (returned === count) same += members.length;
    }
    assert(same === test.consistent_count, "Inconsistent repeat counts in this map.");
    checks.set(index, {count, same, radius:test.radius_mm, groups:test.groups});
  }
  return checks;
}
function readMap(payload) {
  const {record: r, gallery: g} = payload;
  assert(r?.schema === "sherd-fit/vessel-1" && g, "Choose review.html from a Sherd Fit vessel study.");
  assert(Array.isArray(r.internal?.crossings) && Array.isArray(r.internal.suspected),
    "This earlier map lacks the surface checks. Run Map to vessel again.");
  assert(hash(r.placements_sha256) && hash(r.tray) && hash(r.reference.sha256));
  assert(typeof r.reference.file === "string" && typeof r.title === "string");
  assert(positive(r.tolerance_mm) && positive(r.mm_per_unit));
  assert(Array.isArray(r.trials) && r.trials.length && r.trials.length <= 21);
  const bySection = new Map(), ids = new Set();
  for (const {id, members} of r.sections) {
    assert(/^[AS]\d+$/.test(id) && !bySection.has(id) && Array.isArray(members) && members.length);
    for (const k of members) {
      assert(/^S\d+$/.test(k) && !ids.has(k) && r.scans[k].section === id && hash(r.scans[k].sha256));
      ids.add(k);
    }
    bySection.set(id, members);
  }
  assert(ids.size && ids.size === r.eligible);
  assert(g.dims.length === 2 && g.dims.every(positive));
  for (const k of views) {
    const [az, el, ppm] = g.cameras[k];
    assert(Number.isFinite(az) && Number.isFinite(el) && positive(ppm));
    raster(g.backgrounds[k]);
  }
  const native = r.trials.findIndex(t => t.scale === 1);
  const valid = i => Number.isInteger(i) && i >= 0 && i < r.trials.length;
  assert(native >= 0 && valid(r.preferred) && (r.turn_check.preferred === null || valid(r.turn_check.preferred)));
  const images = r.trials.map((t, i) => {
    assert(positive(t.scale) && (!i || r.trials[i-1].scale < t.scale));
    assert(t.extent_mm.length === 3 && t.extent_mm.every(x => Number.isFinite(x) && x >= 0));
    assert(t.sensitivity.marked_share == null || fraction(t.sensitivity.marked_share));
    assert(fraction(t.observed_support) && fraction(t.close_support) && fraction(t.footprint.fraction));
    assert(t.turns.fraction === null || fraction(t.turns.fraction));
    assert(Number.isInteger(t.overlap.surface_pairs) && t.overlap.found.length === 0,
      "This map lacks a clear surface check. Run Map to vessel again.");
    let n = 0;
    for (const id of Object.keys(t.selected)) {
      assert(bySection.has(id) && ["ambiguous", "proposed"].includes(t.states[id]));
      n += bySection.get(id).length;
    }
    assert(t.count === n && Number.isInteger(t.ambiguous_count) && t.ambiguous_count <= n);
    assert(Object.values(t.departures).flat().every(k => ids.has(k)));
    assert(Number.isInteger(t.sensitivity.at_2mm.count) && Number.isInteger(t.sensitivity.without_marked.count));
    const set = {};
    for (const k of views) {
      const photo = g.frames["size" + i].views[k];
      if (n === 0) {
        assert(photo === null);
        set[k] = null;
        continue;
      }
      raster(photo.image);
      if (photo.ppm != null || photo.background != null) {
        assert(positive(photo.ppm));
        raster(photo.background);
      }
      for (const [id, x, y] of photo.labels) {
        assert(ids.has(id) && isHere(t, r.scans[id].section));
        assert(fraction(x/g.dims[0]) && fraction(y/g.dims[1]));
      }
      set[k] = {image: photo.image, background: photo.background, ppm: photo.ppm, labels: photo.labels};
    }
    return set;
  });
  const first = maps[0];
  if (first) {
    const ref = first.r;
    assert(r.tray === ref.tray && r.mm_per_unit === ref.mm_per_unit, "These scans or units differ. Choose another map of this tray.");
    assert(r.placements_sha256 === ref.placements_sha256,
      "The saved joins differ. Use maps made from the same placements.json.");
    assert(r.tolerance_mm === ref.tolerance_mm,
      "This map uses a different wall distance. Choose a map at " + ref.tolerance_mm + " mm.");
    assert(r.eligible === ref.eligible && bySection.size === first.bySection.size &&
      [...ids].every(id => r.scans[id].sha256 === ref.scans[id]?.sha256 && r.scans[id].section === ref.scans[id].section),
      "The active sherds or their sections differ.");
    assert(views.every(k => g.cameras[k][0] === first.cameras[k][0] && g.cameras[k][1] === first.cameras[k][1]),
      "The viewing directions differ between these studies.");
    assert(["min_mm", "angle_deg", "draws"].every(k => r.turn_check[k] === ref.turn_check[k]) &&
      [...bySection.keys()].every(id => r.turn_check.population[id] === ref.turn_check.population[id]),
      "These studies measured wall turns differently.");
  }
  return {r, images, native, bySection, dims: g.dims, cameras: g.cameras, backgrounds: g.backgrounds,
    clay:material(r), checks:repeats(r, bySection)};
}
function accept(source) {
  try {
    const map = readMap(source);
    const ref = map.r.reference;
    const n = maps.length + 1;
    if (ref.regions) {
      assert(Array.isArray(ref.regions.boxes) && ref.regions.guide_sha256 === ref.sha256 &&
        ref.regions.units === ref.units && ref.region_share > 0 && ref.region_share <= 1 &&
        ref.fit_share > 0 && ref.fit_share <= 1, "Check the saved areas for this guide.");
    }
    map.label = n + "  ·  " + (ref.ignore_marked ? "Unmarked only  ·  " : "") +
      (ref.regions ? "Local exclusions  ·  " : "") + ref.file;
    maps.push(map);
    for (const c of cards) c.get(".guide").add(new Option(map.label, String(n-1)));
  } catch (error) {
    if (error instanceof TypeError || error instanceof SyntaxError)
      throw new Error("The comparison could not read this vessel study. Check that its review.html is complete.");
    throw error;
  }
}
function extract(text) {
  const tag = '<script type="application/json" id="payload">';
  const at = text.indexOf(tag), end = text.indexOf("<" + "/script>", at);
  assert(at >= 0 && end > at, "Choose review.html from a Sherd Fit vessel study, with its saved projections.");
  try {
    return JSON.parse(text.slice(at + tag.length, end));
  } catch {
    throw new Error("The saved map data could not be read. Check that the file is complete.");
  }
}
function showNote(message) {
  $("notice").hidden = !message;
  $("notice").textContent = message;
}
function initialise(old) {
  if (old === maps.length) return;
  $("reset").hidden = $("pair").hidden = false;
  $("welcome").hidden = true;
  if (!old) {
    setSource(cards[0], 0, true);
    setSource(cards[1], maps.length > 1 ? 1 : 0, maps.length > 1);
  } else {
    setSource(cards[1], old, true);
  }
  // With the same physical guide, isolate the effect of masking instead
  // of switching between both a different surface and a different size.
  const [a,b] = cards.map(c => maps[c.index].r.reference);
  if (a.sha256 === b.sha256 && a.units && a.units === b.units &&
      (Boolean(a.ignore_marked) !== Boolean(b.ignore_marked) || JSON.stringify(a.regions) !== JSON.stringify(b.regions))) {
    if (!old) cards[0].size = maps[cards[0].index].native;
    const same = maps[cards[1].index].r.trials.findIndex(t => t.scale === row(cards[0]).scale);
    if (same >= 0) cards[1].size = same;
  }
  redraw();
}
let loading = false;
async function importFiles(files) {
  if (loading || !files.length) return;
  loading = true;
  $("pick").disabled = $("first").disabled = $("reset").disabled = true;
  const old = maps.length, failures = [];
  for (const file of files) {
    showNote("Reading " + file.name + " locally…");
    try {
      assert(/\.html?$/i.test(file.name), "Choose a saved review.html file.");
      accept(extract(await file.text()));
    } catch (e) {
      failures.push(file.name + " — " + e.message);
    }
  }
  try {
    initialise(old);
    showNote(failures.join("\n"));
    if (failures.length) $("notice").scrollIntoView({block:"nearest"});
  } finally {
    $("pick").disabled = $("first").disabled = $("reset").disabled = loading = false;
  }
}

function setSource(c, index, preferTurn) {
  const {r, native} = maps[index], turn = r.turn_check.preferred;
  c.index = index;
  c.size = preferTurn ? turn ?? r.preferred :
    r.preferred !== cards[0].size ? r.preferred : native;
  c.get(".guide").value = String(index);
  c.get(".guide").title = r.reference.file;
  c.get(".caption").textContent = r.title + "  ·  " + r.reference.sha256.slice(0, 8) +
    (r.reference.ignore_marked ? "  ·  Amber excluded from fitting" : "") +
    (r.reference.regions ? "  ·  Violet areas excluded (" + percent(r.reference.region_share) + ")" : "");
  c.get(".size").replaceChildren(...r.trials.map((t, i) => new Option(scale(t), String(i))));
  c.get("input").max = r.trials.length - 1;
  c.get("input").disabled = c.get(".size").disabled = r.trials.length === 1;
  c.get(".turn").hidden = turn === null || turn === r.preferred;
  c.get(".turn").textContent = turn === null ? "" : "Wall turns · " + scale(r.trials[turn]);
  c.get(".fit").textContent = (turn === r.preferred ? "Fit & turns · " : "Wall fit · ") + scale(r.trials[r.preferred]);
}
const cc = mm3 => (mm3/1000).toLocaleString("en-AU", {maximumFractionDigits:mm3 < 10000 ? 2 : 0}) + " cm³";
function syncAssumption() {
  const [a,b] = cards.map(c => maps[c.index].clay);
  const picker = $("pair-margin");
  const same = (x,y) => Math.abs(x-y) <= 1e-8*Math.max(x,y,1);
  const shared = a && b && same(a.total, b.total) && a.limits.length &&
    a.limits.length === b.limits.length && a.limits.every((v,i) =>
      v.margin_mm === b.limits[i].margin_mm && same(v.upper_mm3,b.limits[i].upper_mm3));
  $("budget").hidden = !shared;
  if (!shared) {
    picker.replaceChildren();
    return;
  }
  const previous = picker.selectedOptions[0]?.text;
  const options = [new Option("Full extent in each enclosure","-1"),
    ...a.limits.map((v,i) => new Option("Every surface within " + v.margin_mm + " mm",String(i)))];
  if (options.length !== picker.length || options.some((o,i) => o.text !== picker.options[i].text)) {
    picker.replaceChildren(...options);
    picker.value = options.find(o => o.text === previous)?.value ?? "-1";
  }
  const bound = a.limits[Number(picker.value)];
  $("premise").textContent = "Combined upper limit for both maps · " + cc(bound?.upper_mm3 ?? a.total) +
    (bound ? ". Each point on every physical surface, including breaks, must lie within " +
      bound.margin_mm + " mm of a scan triangle." : ". Each entire sherd must fit inside its scan’s convex enclosure.");
}
function readings(c) {
  const {r, native} = maps[c.index], t = row(c);
  const facts = c.get(".facts");
  facts.replaceChildren();
  const fact = (name, value, warn = false) => {
    const result = element("dd", value);
    if (warn) result.className = "bad";
    facts.append(element("dt", name), result);
  };
  c.get(".size").value = c.get("input").value = String(c.size);
  c.get("input").setAttribute("aria-valuetext", scale(t));
  current(c.get(".native"), c.size === native);
  current(c.get(".fit"), c.size === r.preferred);
  current(c.get(".turn"), c.size === r.turn_check.preferred);
  fact("Guide in cm", t.extent_mm.map(x => (x/10).toFixed(1)).join(" × "));
  fact("Sherds on guide", t.count + " of " + r.eligible);
  fact("With alternatives", t.ambiguous_count);
  fact("Measured wall supported", percent(t.observed_support));
  fact("Turn pairs supported", percent(t.turns.fraction));
  fact("Wall supported at 2 mm", percent(t.close_support));
  fact("Share of support on marked areas", r.reference.ignore_marked ? "Excluded" :
    r.reference.has_flags && t.count ? percent(t.sensitivity.marked_share) : "—");
  if (maps.some(m => m.r.reference.regions)) {
    fact("Guide surface available", r.reference.regions ? percent(r.reference.fit_share) :
      r.reference.ignore_marked ? "Unmarked only" : "Whole drawing");
  }
  fact("Guide footprint", percent(t.footprint.fraction));
  const {checks, clay} = maps[c.index], test = checks.get(c.size);
  fact(test ? "Within " + test.radius + " mm in all " + test.count + " repeats" : "Repeat check",
    !test ? "Untested" : t.count ? test.same + " of " + t.count : "No placement");
  const condition = $("budget").hidden ? -1 : Number($("pair-margin").value);
  const item = clay?.sizes[c.size];
  const exceeds = condition < 0 ? item?.exceeds_enclosures : item.exceeds_bands[condition];
  fact("Clay in this guide", clay ? cc(t.volume_mm3) : "Unavailable");
  fact("Above scan volume limit?", typeof exceeds !== "boolean" ? "Unavailable" :
    exceeds ? (condition < 0 ? "Yes, if enclosed" : "Yes, at " + clay.limits[condition].margin_mm + " mm") :
      "No · unresolved", exceeds === true);
}
function projection(c) {
  const {images, cameras, dims, backgrounds, r} = maps[c.index];
  const t = row(c), p = images[c.size][view];
  const pixels = (p?.ppm ?? cameras[view][2])/t.scale;
  const box = c.get(".projection").getBoundingClientRect();
  const fit = pixels * Math.min(box.width/dims[0], box.height/dims[1]);
  return {p, pixels, fit, dims, t, c, r, guide: p?.background ?? backgrounds[view]};
}
function paint({p, pixels, fit, dims, t, c, r, guide}, common) {
  const ppm = common ?? fit;
  const sheet = c.get(".sheet"), base = c.get(".base"), top = c.get(".top");
  sheet.style.width = dims[0]*ppm/pixels + "px";
  sheet.style.height = dims[1]*ppm/pixels + "px";
  base.hidden = !$("models").checked;
  if (base.getAttribute("src") !== guide) base.src = guide;
  top.hidden = !p;
  if (p && top.getAttribute("src") !== p.image) top.src = p.image;
  c.get(".none").hidden = Boolean(p);
  const target = Math.min(92, c.get(".projection").clientWidth*.22)/ppm;
  const factor = 10**Math.floor(Math.log10(target));
  const length = (target >= 5*factor ? 5 : target >= 2*factor ? 2 : 1)*factor;
  c.get(".ruler i").style.width = length * ppm + "px";
  c.get(".ruler small").textContent = Number(length.toPrecision(5)) + " mm";
  const labels = c.get(".labels"), off = new Set(Object.values(t.departures).flat());
  labels.replaceChildren();
  if (p && $("tags").checked) {
    for (const [id, x, y] of p.labels) {
      const unit = r.scans[id].section;
      const b = element("button", number(id));
      b.style.left = 100*x/dims[0] + "%";
      b.style.top = 100*y/dims[1] + "%";
      b.title = "Sherd " + number(id) + " · " + unit + (off.has(id) ? " · Local difference" : "");
      b.setAttribute("aria-label", b.title);
      b.classList.toggle("disagrees", off.has(id));
      b.classList.toggle("active", focus === unit);
      b.classList.toggle("faded", !!focus && focus !== unit);
      b.onclick = () => follow(unit);
      labels.append(b);
    }
  }
}
function scene() {
  if (!maps.length) return;
  const both = cards.map(projection);
  const ppm = $("lock").checked ? Math.min(...both.map(p => p.fit)) : null;
  for (const p of both) paint(p, ppm);
  $("scale-note").textContent = ppm ?
    "The scale is identical in both views. " : "The two images fit their own frames. Check the scale bars. ";
  for (const b of document.querySelectorAll("[data-view]")) current(b, b.dataset.view === view);
}
const title = id => id.startsWith("A") ? "Section " + id : "Sherd " + number(id);
const reasons = {overlap:"overlap under review", competing:"competing for space",
  weak:"limited wall agreement", insufficient:"too little wall", ambiguous:"placed with alternatives", proposed:"placed"};
function follow(id) {
  focus = focus === id ? null : id;
  if (focus) $("tags").checked = true;
  selection();
  scene();
}
function repeatPanel(c) {
  const slot = document.createElement("section"), test = maps[c.index].checks.get(c.size);
  slot.append(element("h3",c.letter + "  ·  " + scale(row(c)) + "  /  Repeat searches"));
  if (!test) {
    slot.append(element("p","This size has no repeat check."));
    return slot;
  }
  const part = test.groups[focus];
  let note = "Present in " + part.seen + " of " + test.count + " repeats.";
  if (!isHere(row(c),focus)) {
    slot.append(element("p",note + " No starting position to compare."));
    return slot;
  }
  slot.append(element("p",note + (part.seen ?
    " Within " + test.radius + " mm in " + part.returned + " of " + test.count + " repeats." : "")));
  if (!part.seen) return slot;
  const table = document.createElement("table");
  const header = table.createTHead().insertRow();
  for (const heading of ["Repeat", "Movement", "Z component"]) header.append(element("th", heading));
  const tbody = table.createTBody();
  part.rms_mm.forEach((d, i) => {
    const tr = tbody.insertRow();
    tr.append(element("td", String(i+1)));
    const digits = Math.abs(d - test.radius) < .05 ? 3 : 1;
    tr.append(element("td", d == null ? "Absent" : d.toFixed(digits) + " mm"));
    tr.append(element("td", d == null ? "—" : part.z_rms_mm[i].toFixed(2) + " mm"));
    if (d > test.radius) tr.className = "far";
  });
  slot.append(table);
  return slot;
}
function selection() {
  $("clear").disabled = !focus;
  for (const b of document.querySelectorAll("[data-unit]")) current(b, b.dataset.unit === focus);
  let message = "Dashed outlines mark groups held for an overlap review.";
  if (focus) {
    const list = maps[0].bySection.get(focus);
    const lines = cards.map(c => {
      const t = row(c);
      const warning = t.departures[focus];
      const why = t.states[focus] === "weak" && maps[c.index].r.reference.ignore_marked ?
        "insufficient support on unmarked areas" : reasons[t.states[focus]];
      return c.letter + " · " + (why || "off map") +
        (warning?.length ? ". Local difference on " + warning.map(number).join(", ") : "");
    });
    message = title(focus) + (list.length > 1 ? "   /   " + list.map(number).join(" · ") : "") + "\n" + lines.join("\n");
  }
  $("focus").textContent = message;
  $("motion").hidden = !focus;
  $("motion").replaceChildren(...(focus ? cards.map(repeatPanel) : []));
}
function changes() {
  const [a, b] = cards.map(row), bins = [[], [], [], []], counts = [0, 0, 0, 0];
  const headers = ["On both", "Only on A", "Only on B", "On neither"];
  for (const [id, members] of maps[0].bySection) {
    const bin = (isHere(a, id) ? 0 : 2) + (isHere(b, id) ? 0 : 1);
    counts[bin] += members.length;
    const button = element("button", id.startsWith("A") ? id : number(id));
    button.title = title(id) + " · " + members.map(number).join(" · ");
    button.setAttribute("aria-label", button.title);
    button.dataset.unit = id;
    button.classList.toggle("held", [a, b].some(t => t.states[id] === "overlap"));
    button.onclick = () => follow(id);
    bins[bin].push(button);
  }
  $("buckets").replaceChildren(...bins.map((items, i) => {
    const group = document.createElement("div");
    group.append(element("h3", headers[i] + " · " + counts[i]), ...items);
    return group;
  }));
  const dz = b.extent_mm[2] - a.extent_mm[2];
  const height = Math.abs(dz) < .05 ? "The Z spans agree to 0.1 mm." :
    "B is " + Math.abs(dz).toFixed(1) + " mm " + (dz > 0 ? "taller" : "shorter") + " than A.";
  $("movement").textContent = height + "   " + counts[0] + " of " + maps[0].r.eligible +
    " sherds appear on both guides. " + counts[1] + " appear only on A and " + counts[2] + " only on B.";
  selection();
}
function redraw() {
  const {r} = maps[0];
  $("inventory").textContent = r.eligible + " active sherds · " + r.tolerance_mm + " mm wall check · " +
     maps.length + (maps.length === 1 ? " map · Add a second to compare drawings" : " maps");
  syncAssumption();
  cards.forEach(readings);
  scene();
  changes();
}

for (const c of cards) {
  const choose = index => {c.size = index; redraw()};
  c.get(".guide").onchange = e => {setSource(c, Number(e.target.value), true); redraw()};
  c.get(".size").onchange = c.get("input").oninput = e => choose(Number(e.target.value));
  c.get(".native").onclick = () => choose(maps[c.index].native);
  c.get(".fit").onclick = () => choose(maps[c.index].r.preferred);
  c.get(".turn").onclick = () => choose(maps[c.index].r.turn_check.preferred);
}
$("height").onclick = () => {
  const [a, b] = cards;
  const distance = t => Math.abs(t.extent_mm[2] - row(a).extent_mm[2]);
  const trials = maps[b.index].r.trials;
  let best = b.size;
  trials.forEach((t, i) => {
    if (distance(t) < distance(trials[best])) best = i;
  });
  b.size = best;
  redraw();
};
$("swap").onclick = () => {
  const state = cards.map(c => [c.index, c.size]).reverse();
  cards.forEach((c, i) => {
    setSource(c, state[i][0], true);
    c.size = state[i][1];
  });
  redraw();
};
$("pair-margin").onchange = () => {
  syncAssumption();
  cards.forEach(readings);
};
$("clear").onclick = () => follow(null);
for (const id of ["lock", "models", "tags"]) $(id).onchange = scene;
for (const b of document.querySelectorAll("[data-view]")) b.onclick = () => {view = b.dataset.view; scene()};
new ResizeObserver(scene).observe($("decks"));
$("pick").onclick = $("first").onclick = () => $("incoming").click();
$("incoming").onchange = e => {
  importFiles(Array.from(e.target.files));
  e.target.value = "";
};
$("reset").onclick = () => {
  maps.length = 0;
  $("pair-margin").replaceChildren();
  focus = null;
  view = "angle";
  for (const c of cards) {
    c.get(".guide").replaceChildren();
    c.get(".top").removeAttribute("src");
    c.get(".base").removeAttribute("src");
  }
  for (const k of ["lock", "models", "tags"]) $(k).checked = true;
  $("pair").hidden = $("reset").hidden = true;
  $("welcome").hidden = false;
  showNote("");
  $("first").focus();
};
window.addEventListener("dragover", e => {
  e.preventDefault();
  if (e.dataTransfer.types.includes("Files")) document.body.classList.add("drag");
});
window.addEventListener("dragleave", e => {if (!e.relatedTarget) document.body.classList.remove("drag")});
window.addEventListener("drop", e => {
  e.preventDefault();
  document.body.classList.remove("drag");
  importFiles(Array.from(e.dataTransfer.files));
});
function start() {
  const initial = $("initial");
  const errors = [];
  for (const source of JSON.parse(initial.textContent)) {
    try {accept(source)}
    catch (error) {errors.push(error.message)}
  }
  initial.remove();
  initialise(0);
  showNote(errors.join("\n"));
}
start();
