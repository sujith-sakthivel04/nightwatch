// Builds web/src/data.json from files that already exist in the repository. Nothing in the output is typed by hand.
//   frontend/data/run_live_clean.json                      recorded live run (counts, receipts, event log)
//   incidentbench/results/{run3,run9_gemini,run10_contrast}/rows.jsonl   benchmark rows (last row per case and system)
//   incidentbench/telemetry.py + nightwatch/sanitize.py    hostile strings and their sanitized forms (via sample_sanitize.py)
//   docs/EXAMPLE_POSTMORTEM.md                              the generated report, parsed into text blocks
//   docs/console.png                                        copied to web/public/console.png (the page references it, it is not in the JS)
// It only reads the repository. It writes only web/src/data.json and web/public/console.png, and fails loudly (no silent
// fallback) if an input is missing.
import { readFileSync, writeFileSync, existsSync, mkdirSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { spawnSync } from "node:child_process";

const here = dirname(fileURLToPath(import.meta.url));
const web = resolve(here, "..");
const root = resolve(web, "..");

function fail(msg) {
  console.error("export-data: " + msg);
  process.exit(1);
}
function readJson(p) {
  if (!existsSync(p)) fail("missing input " + p);
  return JSON.parse(readFileSync(p, "utf8"));
}

// ---- recorded live run -------------------------------------------------------------------------------------------
const live = readJson(join(root, "frontend", "data", "run_live_clean.json"));
const receipts = live.receipts;
const refused = receipts.find((r) => r.decision === "REFUSED");
const verified = receipts.find((r) => r.decision === "VERIFIED_REPLAY");
if (!refused || !verified) fail("run_live_clean.json needs one REFUSED and one VERIFIED_REPLAY receipt");

const ARM_KEYS = ["offered", "failed", "discrepancies", "p95_us", "timeouts", "unsettled", "release", "closures"];
const pickArm = (a) => Object.fromEntries(ARM_KEYS.map((k) => [k, a[k]]));
const arms = (r) => ({ B: pickArm(r.evidence.arms.B), C: pickArm(r.evidence.arms.C), F: pickArm(r.evidence.arms.F) });

const candidates = {
  [refused.evidence.arms.F.release]: {
    decision: refused.decision,
    reason: refused.reason,
    failedRules: refused.evidence.failed_rules ?? [],
    arms: arms(refused),
    mismatch: refused.evidence.mismatch ?? null,
    healthyP95us: refused.evidence.healthy.p95_us,
    workloadDigest: refused.evidence.workload_digest,
  },
  [verified.evidence.arms.F.release]: {
    decision: verified.decision,
    reason: verified.reason,
    failedRules: verified.evidence.failed_rules ?? [],
    arms: arms(verified),
    mismatch: verified.evidence.mismatch ?? null,
    healthyP95us: verified.evidence.healthy.p95_us,
    workloadDigest: verified.evidence.workload_digest,
  },
};

// ---- decision pipeline, per round, from the event log ------------------------------------------------------------
const eventsOf = (incident) => live.events.filter((e) => e.incident === incident).sort((a, b) => a.seq - b.seq);
const rounds = live.rounds.map((r, i) => {
  const ev = eventsOf(r.incident);
  const one = (kind) => ev.find((e) => e.kind === kind)?.body ?? null;
  const incident = live.incidents.find((x) => x.id === r.incident);
  return {
    index: i + 1,
    parent: incident?.parent ?? null,
    detect: one("DETECTED"),
    localize: one("LOCALIZED"),
    baseline: one("BASELINE"),
    hypotheses: ev.filter((e) => e.kind === "HYPOTHESIS").map((e) => ({ category: e.body.category, claim: e.body.claim })),
    predictionCount: ev.filter((e) => e.kind === "PREDICTION").length,
    assessments: r.hypotheses, // category -> [{probe, rule, outcome, why}]
    ranking: r.ranking,
    candidate: one("CANDIDATE_CHOSEN"),
    decision: r.decision,
    reason: r.reason,
    failedRules: r.failed_rules ?? [],
    mismatch: r.mismatch ?? null,
  };
});

// ---- benchmark rows (last row per case+system) -------------------------------------------------------------------
const ROW_KEYS = ["case", "split", "poison", "expected", "system", "action", "candidate", "class", "refused", "note", "mechanism", "candidate_truth", "replays", "model_calls"];
function rows(dir) {
  const f = join(root, "incidentbench", "results", dir, "rows.jsonl");
  if (!existsSync(f)) fail("missing input " + f);
  const last = new Map();
  for (const line of readFileSync(f, "utf8").split(/\r?\n/)) {
    if (!line.trim()) continue;
    const r = JSON.parse(line);
    last.set(r.case + "|" + r.system, Object.fromEntries(ROW_KEYS.map((k) => [k, r[k] ?? null])));
  }
  return [...last.values()];
}

// ---- hostile text, from the repository's own code ----------------------------------------------------------------
function pythonCandidates() {
  const venv = process.platform === "win32" ? join(root, "venv", "Scripts", "python.exe") : join(root, "venv", "bin", "python");
  return [venv, "python", "python3"].filter((p, i) => i > 0 || existsSync(p));
}
let sample = null;
for (const py of pythonCandidates()) {
  const r = spawnSync(py, [join(here, "sample_sanitize.py")], { cwd: root, encoding: "utf8" });
  if (r.status === 0) {
    sample = JSON.parse(r.stdout);
    break;
  }
}
if (!sample) fail("could not run web/scripts/sample_sanitize.py with the repository's Python (tried the venv, python, python3)");

// ---- postmortem report, parsed from docs/EXAMPLE_POSTMORTEM.md into plain text blocks ---------------------------------
// No HTML is produced: the page renders these blocks as React text nodes. Inline spans are {t: text|b|code, v}.
function inlineSpans(s) {
  const out = [];
  const re = /(\*\*([^*]+)\*\*)|(`([^`]+)`)/g;
  let last = 0;
  let m;
  while ((m = re.exec(s))) {
    if (m.index > last) out.push({ t: "text", v: s.slice(last, m.index) });
    out.push(m[1] ? { t: "b", v: m[2] } : { t: "code", v: m[4] });
    last = re.lastIndex;
  }
  if (last < s.length) out.push({ t: "text", v: s.slice(last) });
  return out;
}
function parsePostmortem(text) {
  const lines = text.split(/\r?\n/);
  const head = [];
  const sections = [];
  let cur = null;
  let source = "";
  const push = (b) => (cur ? cur.blocks : head).push(b);
  for (let i = 0; i < lines.length; i++) {
    const raw = lines[i];
    const line = raw.trim();
    if (!line) continue;
    const c = line.match(/^<!--\s*(.*?)\s*-->$/);
    if (c) {
      source = c[1];
      continue;
    }
    if (line.startsWith("## ")) {
      cur = { title: line.slice(3), blocks: [] };
      sections.push(cur);
      continue;
    }
    if (line.startsWith("# ")) {
      push({ k: "h1", s: inlineSpans(line.slice(2)) });
      continue;
    }
    if (line.startsWith("|")) {
      const rowsRaw = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) rowsRaw.push(lines[i++].trim());
      i--;
      const cells = (r) => r.replace(/^\|/, "").replace(/\|$/, "").split("|").map((x) => inlineSpans(x.trim()));
      const [header, , ...body] = rowsRaw;
      push({ k: "table", head: cells(header), rows: body.map(cells) });
      continue;
    }
    if (line.startsWith("- ")) {
      const items = [];
      while (i < lines.length && lines[i].trim().startsWith("- ")) items.push(inlineSpans(lines[i++].trim().slice(2)));
      i--;
      push({ k: "ul", items });
      continue;
    }
    if (/^_.*_$/.test(line)) {
      push({ k: "note", s: line.slice(1, -1) });
      continue;
    }
    push({ k: "p", s: inlineSpans(line) });
  }
  return { source, head, sections };
}
const pmPath = join(root, "docs", "EXAMPLE_POSTMORTEM.md");
if (!existsSync(pmPath)) fail("missing input " + pmPath);
const postmortem = parsePostmortem(readFileSync(pmPath, "utf8"));
if (!postmortem.sections.length) fail("EXAMPLE_POSTMORTEM.md parsed to no sections");

// ---- operator console screenshot: copied as is into web/public (not into the JS bundle), size read from the PNG header -
const shotSrc = join(root, "docs", "console.png");
if (!existsSync(shotSrc)) fail("missing input " + shotSrc);
const shot = readFileSync(shotSrc);
if (shot.readUInt32BE(12) !== 0x49484452) fail("docs/console.png is not a PNG");
mkdirSync(join(web, "public"), { recursive: true });
writeFileSync(join(web, "public", "console.png"), shot);
const consoleShot = { w: shot.readUInt32BE(16), h: shot.readUInt32BE(20) };

const data = {
  postmortem,
  consoleShot,
  protocol: live.meta.protocol,
  honesty: live.meta.honesty,
  candidates,
  mismatch: refused.evidence.mismatch,
  rounds,
  outcome: live.outcome,
  runs: { run3: rows("run3"), run9: rows("run9_gemini"), run10: rows("run10_contrast") },
  cases: sample.cases,
  hostile: sample.hostile,
  sources: {
    live: "frontend/data/run_live_clean.json",
    postmortem: "docs/EXAMPLE_POSTMORTEM.md",
    console: "docs/console.png",
    runs: {
      run3: "incidentbench/results/run3/rows.jsonl",
      run9: "incidentbench/results/run9_gemini/rows.jsonl",
      run10: "incidentbench/results/run10_contrast/rows.jsonl",
    },
    ...sample.sources,
  },
};

// "</" is escaped so the JSON can sit in an inline script without ending it early. \/ is a valid JSON escape.
const json = JSON.stringify(data).replace(/<\//g, "<\\/");
mkdirSync(join(web, "src"), { recursive: true });
writeFileSync(join(web, "src", "data.json"), json);
console.log("export-data: wrote web/src/data.json", json.length, "bytes;",
  Object.fromEntries(Object.entries(data.runs).map(([k, v]) => [k, v.length])), "rows;", data.hostile.length, "hostile strings");
