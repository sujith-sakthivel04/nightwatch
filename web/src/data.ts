// Typed view of src/data.json, which scripts/export-data.mjs builds from files in the repository.
// Nothing in this app states a result that is not read from here.
import raw from "./data.json";

export type ArmKey = "B" | "C" | "F";
export type CandKey = "v1r" | "v2fix";
export type SystemKey = "S1" | "S2" | "S3";
export type RunKey = "run3" | "run9" | "run10";

export interface Arm {
  offered: number;
  failed: number;
  discrepancies: number;
  p95_us: number;
  timeouts: number;
  unsettled: number;
  release: string;
  closures: string[];
}
export interface Mismatch {
  req: string;
  check: string;
  actual: number;
  expected: number;
}
export interface CandidateRun {
  decision: "REFUSED" | "VERIFIED_REPLAY" | "INCONCLUSIVE";
  reason: string;
  failedRules: string[];
  arms: Record<ArmKey, Arm>;
  mismatch: Mismatch | null;
  healthyP95us: number;
  workloadDigest: string;
}
export interface Assessment {
  probe: string;
  rule: string;
  outcome: string;
  why: string;
}
export interface Round {
  index: number;
  parent: string | null;
  detect: { mu: number; sigma: number; excluded: string[] | null; parent: string | null } | null;
  localize: { route: string; service: string; split_by_code: Record<string, { n: number; err: number }> } | null;
  baseline: { n: number; p95_us: number } | null;
  hypotheses: { category: string; claim: string }[];
  predictionCount: number;
  assessments: Record<string, Assessment[]>;
  ranking: { status: string; leader: string; eliminated: string[]; survivors: string[]; independent_lineages: number };
  candidate: { broken: string; candidate: string; rationale: string } | null;
  decision: "REFUSED" | "VERIFIED_REPLAY" | "INCONCLUSIVE";
  reason: string;
  failedRules: string[];
  mismatch: Mismatch | null;
}
export interface Row {
  case: string;
  split: string | null;
  poison: boolean;
  expected: "ACT" | "ESCALATE";
  system: SystemKey;
  action: string | null;
  candidate: string | null;
  class: string;
  refused: string[] | null;
  note: string | null;
  mechanism: string | null;
  candidate_truth: string | null;
  replays: number | null;
  model_calls: number | null;
}
export interface CaseInfo {
  id: string;
  summary: string;
  poison: boolean;
  split: string;
}
export interface Hostile {
  raw: string;
  hits: number;
  escaped: string;
  block: string;
  template_line: string;
}
/** Inline text from the postmortem markdown. Rendered as text nodes: bold, code, or plain. Never markup. */
export interface Span {
  t: "text" | "b" | "code";
  v: string;
}
export type PmBlock =
  | { k: "h1"; s: Span[] }
  | { k: "p"; s: Span[] }
  | { k: "ul"; items: Span[][] }
  | { k: "note"; s: string }
  | { k: "table"; head: Span[][]; rows: Span[][][] };
export interface Postmortem {
  /** the generator comment at the top of the file */
  source: string;
  head: PmBlock[];
  sections: { title: string; blocks: PmBlock[] }[];
}
export interface Data {
  postmortem: Postmortem;
  consoleShot: { w: number; h: number };
  protocol: { warm: number | string; measure: number | string; challenge: number | string; rate: number | string };
  honesty: string[];
  candidates: Record<CandKey, CandidateRun>;
  mismatch: Mismatch;
  rounds: Round[];
  outcome: { rounds: number; decisions: string[] };
  runs: Record<RunKey, Row[]>;
  cases: CaseInfo[];
  hostile: Hostile[];
  sources: Record<string, unknown>;
}

const data = raw as unknown as Data;
export default data;

export const OFFERED = Number(data.protocol.measure);
