"use strict";
// Every piece of text from the server is inserted with textContent. Incident data can contain hostile free text; it is never parsed as HTML.
const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
let cfg = {}, selected = null, source = null, lastSeq = 0, pending = null, listSig = "", cardSig = "", noteDraft = "";

function banner(msg, kind) { const b = $("banner"); b.textContent = msg; b.className = kind || ""; b.hidden = !msg; }

// Persistent notice (not replaced by status messages): shown whenever the server says its runtime is simulated.
function showRuntime() {
  const b = $("runtime");
  const simulated = typeof cfg.runtime === "string" && cfg.runtime.indexOf("SIMULATED") === 0;
  b.hidden = !simulated;
  b.textContent = simulated ? "SIMULATED runtime: Execute changes an in-memory stand-in, not a real cluster." : "";
}

async function api(path, opts) {
  const r = await fetch(path, opts);
  const text = await r.text();
  let data; try { data = JSON.parse(text); } catch { data = text; }
  if (!r.ok) throw new Error((data && data.error) || ("HTTP " + r.status));
  return data;
}
const post = (path, body) => api(path, { method: "POST", headers: { "Content-Type": "application/json", "Authorization": "Bearer " + $("token").value }, body: JSON.stringify(body || {}) });
const tone = (s) => ({ VERIFIED_REPLAY: "good", APPLIED: "good", REFUSED: "bad", ESCALATED: "warn", QUARANTINED: "bad", INVALIDATED: "warn", REVOKED: "warn", EXPIRED: "warn", AUTHORIZED: "warn" }[s] || "");
const pill = (s) => el("span", "pill " + tone(s), s);

// Periodic refreshes rebuild the DOM. Remember which control had keyboard focus (by a data attribute, compared as a string, never used
// in a selector) and put focus back, so tabbing through the page is not interrupted every few seconds.
const focusedKey = (attr) => { const a = document.activeElement; return a && a.dataset && a.dataset[attr] ? a.dataset[attr] : null; };
function refocus(root, attr, key) {
  if (!key) return;
  for (const n of root.querySelectorAll("[data-" + attr + "]")) { if (n.dataset[attr] === key) { n.focus(); return; } }
}

async function loadList() {
  const rows = await api("/api/incidents");
  const sig = JSON.stringify(rows) + "|" + selected;
  if (sig === listSig) return;                                   // nothing changed: leave the DOM (and focus) alone
  listSig = sig;
  const keep = focusedKey("inc");
  const ul = $("list"); ul.replaceChildren();
  if (!rows.length) { ul.append(el("li", "muted", "No incidents yet.")); return; }
  for (const r of rows) {
    const li = el("li"), b = el("button");
    b.type = "button"; b.dataset.inc = r.id; b.setAttribute("aria-current", String(r.id === selected));
    b.append(el("span", "mono", r.id.slice(0, 8) + " "), pill(r.action || r.decision || r.phase), el("div", "muted", r.created + " · " + r.events + " events"));
    b.addEventListener("click", () => select(r.id));
    li.append(b); ul.append(li);
  }
  refocus(ul, "inc", keep);
}

async function loadPostmortem(id, pre, btn) {
  btn.disabled = true; pre.hidden = false; pre.textContent = "Loading postmortem…";
  try {
    const text = await api("/api/incidents/" + id + "/postmortem");
    if (selected === id) pre.textContent = text;                 // ignore a slow answer for an incident that is no longer selected
  } catch (e) {
    if (selected === id) pre.textContent = "Could not load the postmortem: " + e.message;
  } finally {
    btn.disabled = false; btn.textContent = "Reload postmortem";
  }
}

function select(id) {
  selected = id; lastSeq = 0; pending = null; cardSig = ""; noteDraft = ""; listSig = "";
  if (source) source.close();
  const d = $("detail"); d.replaceChildren();
  const tl = el("ol"); tl.id = "timeline"; tl.tabIndex = 0; tl.setAttribute("aria-label", "Incident events (scrollable)");
  d.append(el("div", "card", ""), el("div", "card"));
  d.children[1].append(el("h2", "", "Live timeline"), tl);
  const pmCard = el("div", "card"); pmCard.append(el("h2", "", "Postmortem"));
  const pmBtn = el("button", "act ghost", "Reload postmortem"); pmBtn.type = "button";
  const pre = el("pre", "", ""); pre.hidden = true; pre.tabIndex = 0; pre.setAttribute("aria-label", "Postmortem text (scrollable)");
  pmBtn.addEventListener("click", () => loadPostmortem(id, pre, pmBtn));
  pmCard.append(pmBtn, pre); d.append(pmCard);
  loadPostmortem(id, pre, pmBtn);                                // loaded automatically when an incident is selected
  source = new EventSource("/api/incidents/" + id + "/stream");
  source.addEventListener("event", (ev) => {
    const m = JSON.parse(ev.data); if (m.seq <= lastSeq) return; lastSeq = m.seq;
    const li = el("li"); li.append(el("span", "muted", String(m.seq)), el("span", "muted", m.at.replace("T", " ").slice(0, 19)), el("span", "", m.kind + (m.step ? " · " + m.step : "")));
    tl.append(li); tl.scrollTop = tl.scrollHeight;
  });
  refresh(); loadList();
}

async function refresh() {
  if (!selected) return;
  let d; try { d = await api("/api/incidents/" + selected); } catch (e) { banner(e.message, "err"); return; }
  const sig = JSON.stringify(d);
  if (sig === cardSig) return;                                   // unchanged: do not rebuild (keeps keyboard focus and a half-typed note)
  cardSig = sig;
  const keep = focusedKey("key");
  const card = $("detail").children[0]; card.replaceChildren();
  const h = el("div"); h.append(el("strong", "", "Incident "), el("span", "mono", d.id + " "), pill(d.phase)); card.append(h);
  card.append(el("div", "muted", "opened " + d.created + " · lease epochs " + d.epoch + " · " + d.events + " events" + (d.parent ? " · follow-up to " + d.parent.slice(0, 8) : "")));
  if (d.receipt) {
    const r = d.receipt, l = el("div"); l.append(document.createTextNode("Verifier decision: "), pill(r.decision)); card.append(l);
    card.append(el("div", "muted", r.reason), el("div", "mono", "receipt " + r.id), el("div", "mono", "digest " + r.digest), el("div", "muted", "expires " + r.expires));
  }
  const row = el("div", "row");
  if (d.action) {
    const a = d.action; card.append(el("div", "", "Action: ")); card.lastChild.append(pill(a.status), el("span", "mono", " " + a.id));
    if (a.observed && Object.keys(a.observed).length) card.append(el("div", "mono", JSON.stringify(a.observed)));
    if (a.status === "AUTHORIZED") {
      row.append(button("revoke", "Revoke", "danger", () => confirmThen("revoke", () => post("/api/actions/" + a.id + "/revoke"), "Revoke approval")));
      if (cfg.execute_enabled) row.append(button("execute", "Execute (simulated runtime)", "", () => confirmThen("execute", () => post("/api/actions/" + a.id + "/execute"), "Run the fix now (simulated)")));
    }
    if (a.status === "QUARANTINED") {
      const note = el("input"); note.type = "text"; note.placeholder = "what did you check by hand?"; note.setAttribute("aria-label", "resolution note");
      note.dataset.key = "note"; note.value = noteDraft; note.addEventListener("input", () => { noteDraft = note.value; });
      row.append(note, button("resolve", "Resolve quarantine", "danger", () => confirmThen("resolve", () => post("/api/actions/" + a.id + "/resolve", { note: note.value }), "Lift quarantine")));
    }
  } else if (d.receipt && d.receipt.decision === "VERIFIED_REPLAY") {
    row.append(button("approve", "Approve this fix", "", () => confirmThen("approve", () => post("/api/incidents/" + d.id + "/approve", { receipt: d.receipt.id, digest: d.receipt.digest }), "Approve exactly this receipt")));
  }
  if (!cfg.mutations_enabled && row.children.length) card.append(el("div", "muted", "Server has no NW_CONSOLE_TOKEN set: actions are disabled."));
  card.append(row);
  refocus(card, "key", keep);
}
function button(key, label, kind, fn) { const b = el("button", "act " + kind, label); b.type = "button"; b.dataset.key = key; b.addEventListener("click", fn); return b; }

// Two-step confirm without dialogs: first click arms, second click (within 6 s) sends. Digest binding is enforced by the database anyway.
function confirmThen(key, fn, label) {
  if (!$("token").value) { banner("Enter the operator token first.", "err"); return; }
  if (pending && pending.key === key) { clearTimeout(pending.t); pending = null; go(fn); return; }
  if (pending) clearTimeout(pending.t);
  pending = { key, t: setTimeout(() => { pending = null; banner("", ""); }, 6000) };
  banner(label + ": click the same button again within 6 seconds to confirm.", "");
}
async function go(fn) {
  try { const r = await fn(); banner("Done: " + JSON.stringify(r), "ok"); } catch (e) { banner("Refused: " + e.message, "err"); }
  cardSig = ""; listSig = "";                                    // force a rebuild: the action state just changed
  refresh(); loadList();
}

(async () => {
  try { cfg = await api("/api/config"); } catch (e) { banner(e.message, "err"); }
  showRuntime();
  if (!cfg.mutations_enabled) banner("Read-only: no NW_CONSOLE_TOKEN is configured on the server.", "");
  loadList().catch((e) => banner(e.message, "err"));
  setInterval(() => loadList().catch(() => {}), 5000); setInterval(refresh, 3000);
})();
