const KINDS = [["value", "Single value"], ["compare", "Comparison"], ["no_data", "No data"], ["off_topic", "Off topic"],
  ["extreme", "Which month or week"], ["chain", "Two steps"]];
const METRICS = {km: "Running, km per day", sleep_hours: "Sleep, hours", sleep_score: "Sleep score", hrv_last_night: "HRV, ms",
  resting_hr: "Resting heart rate, bpm", body_battery_at_wake: "Body Battery at wake-up", stress_avg: "Stress", steps: "Steps per day"};
const MARK = {correct: "✓", wrong: "✕", abstained: "–"}, WORD = {correct: "Right", wrong: "Wrong", abstained: "Declined"};
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const DAY = 864e5, $ = id => document.getElementById(id), day = s => Date.parse(s) / DAY;
const css = getComputedStyle(document.documentElement), colour = n => css.getPropertyValue("--" + n).trim();

function el(tag, attrs = {}, ...kids) {
  const svg = ["svg", "g", "rect", "circle", "line", "text", "title"].includes(tag);
  const e = svg ? document.createElementNS("http://www.w3.org/2000/svg", tag) : document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (v != null) e.setAttribute(k, v);
  e.append(...kids.filter(k => k != null));
  return e;
}
const nice = s => `${+s.slice(8)} ${MONTHS[+s.slice(5, 7) - 1]} ${s.slice(0, 4)}`;
function spanText([a, b]) {
  if (a === b) return nice(a);
  const last = new Date(Date.UTC(+b.slice(0, 4), +b.slice(5, 7), 0)).getUTCDate();
  if (a.slice(0, 7) === b.slice(0, 7) && a.endsWith("-01") && +b.slice(8) === last) return `${MONTHS[+a.slice(5, 7) - 1]} ${a.slice(0, 4)}`;
  return `${nice(a)} to ${nice(b)}`;
}

function rightAnswer(q) {
  if (q.kind === "no_data") return ["there are no data for that period"];
  if (q.kind === "off_topic") return ["decline, the tools cannot answer this"];
  if (q.kind === "compare") return [{up: "higher", down: "lower", none: "no real difference"}[q.gold],
    `, ${spanText(q.right[0])} against ${spanText(q.right[1])}`];
  if (q.kind === "extreme") return [spanText(q.right[0])];
  return [q.gold, `, ${spanText(q.right[0])}`];
}

/* One chart per metric: the data, then one lane per system with the days it read. */
function chart(q, metric, width) {
  const s = DEMO.scenarios[q.scenario], start = day(s.start), vals = s.data[metric], known = vals.filter(v => v != null);
  const left = 66, right = width - 6, top = 6, bottom = 118, laneH = 13;
  const x = d => left + (d - start) / s.days * (right - left);
  const min = metric === "km" ? 0 : Math.min(...known), max = Math.max(...known), y = v => bottom - (v - min) / (max - min) * (bottom - top);
  const reads = {agent: q.agent.steps.flatMap(t => t.metric === metric ? t.spans.map(p => ({span: p})) : []),
    pipeline: q.pipeline.reads.filter(r => r.metric === metric)};
  const lanes = [["agent", "Agent"], ["pipeline", "Pipeline"]];
  const summary = lanes.map(([k, n]) => `${n} read ${reads[k].map(r => spanText(r.span)).join(" and ") || "nothing"}`).join(". ");
  const root = el("svg", {height: 182, viewBox: `0 0 ${width} 182`, role: "img", "aria-label": `${METRICS[metric]}, daily. ${summary}.`});
  const inside = ([a, b]) => day(b) >= start && day(a) < start + s.days;
  const box = ([a, b]) => { const l = Math.max(left, x(day(a))), r = Math.min(right, x(day(b) + 1)); return [l, Math.max(r - l, 4)]; };

  for (const p of q.right.filter(inside)) { const [l, w] = box(p); root.append(el("rect", {x: l, y: top, width: w, height: 162 - top, fill: colour("right")})); }
  vals.forEach((v, i) => {
    if (v == null || (metric === "km" && !v)) return;
    root.append(metric === "km" ? el("rect", {x: x(start + i), y: y(v), width: Math.max(1.6, (right - left) / s.days * .8), height: bottom - y(v), fill: colour("ink")})
      : el("circle", {cx: x(start + i + .5), cy: y(v), r: 1.5, fill: colour("soft")}));
  });
  const show = v => metric === "steps" ? Math.round(v / 1000) + "k" : metric === "sleep_hours" || metric === "km" ? v.toFixed(0) : Math.round(v);
  for (const v of [min, max]) root.append(el("text", {x: left - 6, y: v === max ? top + 10 : bottom, "text-anchor": "end", "font-size": 12, fill: colour("soft")}, String(show(v))));
  for (let y0 = +s.start.slice(0, 4), m = +s.start.slice(5, 7); ; m++) {
    const a = Date.UTC(y0, m, 1) / DAY, b = Date.UTC(y0, m + 1, 1) / DAY;
    if (a >= start + s.days) break;
    root.append(el("line", {x1: x(a), x2: x(a), y1: top, y2: 162, stroke: colour("line"), "stroke-width": 1}));
    const mean = vals.slice(a - start, b - start).filter(v => v != null);
    if (metric !== "km") { const v = mean.reduce((p, c) => p + c, 0) / mean.length;
      root.append(el("line", {x1: x(a), x2: Math.min(right, x(b)), y1: y(v), y2: y(v), stroke: colour("ink"), "stroke-width": 2.5})); }
    root.append(el("text", {x: x(a) + 3, y: 177, "font-size": 12, fill: colour("soft")}, MONTHS[m]));
  }
  lanes.forEach(([k, name], i) => {
    const yy = 126 + i * 19;
    root.append(el("text", {x: left - 6, y: yy + 11, "text-anchor": "end", "font-size": 12.5, fill: colour(k)}, name));
    for (const r of reads[k]) {
      if (!inside(r.span)) { if (r.role !== "reference") root.append(el("text", {x: left + 4, y: yy + 11, "font-size": 12.5, fill: colour(k)}, `◂ ${spanText(r.span)}, before the data start`)); continue; }
      const [l, w] = box(r.span);
      root.append(el("rect", {x: l, y: yy, width: w, height: laneH, fill: colour(k), "fill-opacity": r.role === "reference" ? .3 : 1}, el("title", {}, spanText(r.span))));
    }
  });
  return el("figure", {class: "panel"}, el("figcaption", {}, METRICS[metric]), root);
}

function stepText(s) {
  const f = s.facts, span = s.spans.map(spanText).join(" against "), name = METRICS[s.metric]?.split(",")[0] ?? "";
  const by = s.args.group_by, wants = [];
  if (f.note) wants.push(f.note);
  else if (s.tool === "compare_periods") wants.push(`${f.average} against ${f.other_average}, ${f.result.replace(" in period than in other_period", "")}`);
  else if (by && by !== "none") wants.push(s.tool === "get_runs" ? `most distance in ${f.group_with_most_distance}` : `highest in ${f.highest_group}, lowest in ${f.lowest_group}`);
  else if (s.tool === "get_runs") wants.push(`${f.distance}, longest run ${f.longest_run} on ${f.longest_run_date}`);
  else wants.push(`average ${f.average}`);
  return el("li", {}, el("code", {}, s.tool), ` ${name}, ${span}${by && by !== "none" ? `, by ${by}` : ""}. Got: ${wants.join(", ")}.`);
}

/* The two grader mistakes are declared: the verdict stays, the note explains it. */
const disputed = (q, k) => k === "agent" && q.note && q.agent.grade === "wrong";

function side(q, k) {
  const r = q[k], name = k === "agent" ? "Agent" : "Pipeline", stopped = k === "agent" && r.text.startsWith("🔎");
  const reads = k === "agent" ? (r.steps.length ? el("ol", {class: "steps"}, ...r.steps.map(stepText)) : el("p", {class: "small"}, "No tool called."))
    : el("p", {class: "small"}, r.reads.length ? `One calculation: ${r.reads.filter(x => x.role === "main").map(x => `${METRICS[x.metric].split(",")[0]}, ${spanText(x.span)}`).join("; ")}.` : "No calculation.");
  return el("section", {class: k + "-side"}, el("h3", {}, name, el("span", {}, `${MARK[r.grade]} ${disputed(q, k) ? "Marked wrong" : WORD[r.grade]}`)), reads,
    el("blockquote", {lang: "it"}, stopped ? r.draft : r.text),
    k === "agent" && q.note ? el("p", {class: "note"}, q.note) : null,
    r.review ? el("p", {class: "note"}, `Description error found on re-reading (by an LLM): ${r.review}.`) : null,
    el("p", {class: "small"}, `${r.seconds.toFixed(1)} s`));
}

let current;
function draw() {
  const q = current, box = $("case"), [bold, rest] = rightAnswer(q);
  const metrics = [...new Set([...q.agent.steps.map(s => s.metric), ...q.pipeline.reads.map(r => r.metric)])].filter(m => METRICS[m]);
  box.replaceChildren(el("h2", {}, q.en), el("p", {class: "it", lang: "it"}, `Asked in Italian: ${q.it}`),
    el("p", {class: "truth"}, "Right answer: ", el("b", {}, bold), rest ?? ""));
  const width = box.clientWidth - parseFloat(getComputedStyle(box).paddingLeft);
  box.append(...metrics.map(m => chart(q, m, width)));
  if (metrics.length) box.append(el("p", {class: "small"}, "Solid bars: days read. Pale bars: the earlier period the pipeline compares with. "
    + (q.right.length ? "Green: the period the right answer comes from." : "")));
  box.append(el("div", {class: "answers"}, side(q, "agent"), side(q, "pipeline")));
}
function pick(id, scroll) {
  current = DEMO.questions.find(q => q.id === id) ?? DEMO.questions.find(q => q.id === "C-chain-1");
  document.querySelectorAll("#list button").forEach(b => b.setAttribute("aria-current", b.dataset.id === current.id));
  draw();
  if (scroll) { history.replaceState(null, "", "#" + current.id); if (matchMedia("(max-width: 58rem)").matches) $("case").scrollIntoView(); }
}

for (const [kind, name] of [...KINDS].reverse()) {
  $("list").append(el("h3", {}, name));
  for (const q of DEMO.questions.filter(q => q.kind === kind)) {
    const b = el("button", {type: "button", "data-id": q.id}, el("span", {}, q.en),
      ...["agent", "pipeline"].map(k => el("span", {class: "mark " + k, role: "img", "aria-label": `${k}: ${WORD[q[k].grade]}`}, MARK[q[k].grade])));
    b.onclick = () => pick(q.id, true);
    $("list").append(b);
  }
}
$("results").append(el("thead", {}, el("tr", {}, ...["Type", "Questions", "Pipeline", "Agent, no check", "Agent, with check"].map(t => el("th", {scope: "col"}, t)))),
  el("tbody", {}, ...KINDS.map(([kind, name]) => {
    const qs = DEMO.questions.filter(q => q.kind === kind), n = f => qs.filter(q => f(q) === "correct").length;
    return el("tr", {}, ...[name, qs.length, n(q => q.pipeline.grade), n(q => q.agent.raw), n(q => q.agent.grade)].map(t => el("td", {}, String(t))));
  })));
pick(location.hash.slice(1));
const chosen = document.querySelector('[aria-current="true"]'), picker = document.querySelector(".picker");
picker.scrollTop = Math.max(0, chosen.offsetTop - picker.offsetTop - picker.clientHeight + 120);
addEventListener("hashchange", () => pick(location.hash.slice(1)));
let last = innerWidth;
addEventListener("resize", () => { if (innerWidth !== last) { last = innerWidth; draw(); } });
