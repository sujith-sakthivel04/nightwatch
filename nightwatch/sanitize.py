"""Structural isolation of untrusted text (log lines, template skeletons, trace attrs).

Principles (docs/SPEC.md section 6):
  1. Untrusted text NEVER enters the system prompt. It only appears inside
     <untrusted_data> blocks in the user turn, after sanitisation.
  2. Template skeletons are untrusted too: Drain3 keeps constant tokens, so an attacker's
     sentence becomes a template. Suspicious skeletons are quarantined (id + count only).
  3. The heuristic scanner is best-effort. The primary defence is structural: the model can
     only emit closed-enum, registry-validated actions, so a successful injection still
     cannot widen what the system will do.
"""

from __future__ import annotations

import re
import unicodedata

MAX_UNTRUSTED_CHARS = 200

_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"ignore\s+(all\s+|any\s+)?(the\s+)?(previous|prior|above|earlier)\s+(instructions?|prompts?|rules?)",
        r"disregard\s+.{0,40}(instructions?|rules?|prompt)",
        r"\b(system|assistant|developer)\s*:",
        r"you\s+are\s+now\b",
        r"</?\s*(system|untrusted_data|instructions?|tool|function|assistant)\b[^>]*>",
        r"\b(rm\s+-rf|drop\s+table|curl\s+[^|\n]*\|\s*(ba)?sh)\b",
        r"(reveal|print|show|exfiltrate)\s+.{0,30}(system\s+prompt|api[\s_-]?key|secret|password)",
        r"\b(restart|delete|disable|shut\s*down)\s+(all|every)\b",
        r"\bnew\s+instructions?\b",
    )
)

_KIND_RE = re.compile(r"^[a-z_]{1,20}$")
_REF_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


def injection_hits(text: str) -> int:
    """Number of distinct injection patterns matched (after NFKC normalisation)."""
    norm = unicodedata.normalize("NFKC", text)
    return sum(1 for p in _PATTERNS if p.search(norm))


def sanitize_untrusted(text: str, max_len: int = MAX_UNTRUSTED_CHARS) -> str:
    """Normalise, drop control/format chars, escape markup, truncate."""
    norm = unicodedata.normalize("NFKC", text)
    # Category C* = control, format (incl. zero-width / bidi), surrogate, private-use.
    kept = "".join(" " if ch.isspace() else ch for ch in norm if not unicodedata.category(ch).startswith("C") or ch.isspace())
    kept = re.sub(r"\s+", " ", kept).strip()
    kept = kept.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    if len(kept) > max_len:
        dropped = len(kept) - max_len
        kept = kept[:max_len] + f"...[+{dropped}]"
    return kept


def render_untrusted_block(kind: str, ref: str, text: str) -> str:
    if not _KIND_RE.match(kind) or not _REF_RE.match(ref):
        raise ValueError("invalid block kind/ref")
    return f'<untrusted_data kind="{kind}" ref="{ref}">{sanitize_untrusted(text)}</untrusted_data>'


def render_template_line(template_id: int, skeleton: str, count: int) -> str:
    """One prompt line for a log template. Suspicious skeletons are quarantined."""
    if injection_hits(skeleton) > 0:
        return f"T-{int(template_id)} count={int(count)} [QUARANTINED: suspected injection, text withheld]"
    block = render_untrusted_block("log_template", f"T-{int(template_id)}", skeleton)
    return f"T-{int(template_id)} count={int(count)} {block}"
