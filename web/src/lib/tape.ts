// Where individual failures and mismatches fall on a tape.
// The COUNTS are the recorded ones (src/data.json). The POSITIONS are drawn from fixed seeds and are illustrative:
// the recorded run keeps per-arm totals, not the index of each failed request. Every page that draws a tape says so.
import data, { OFFERED, type ArmKey, type CandKey } from "../data";

function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function pick(n: number, k: number, seed: number): number[] {
  const want = Math.min(k, n);
  const r = mulberry32(seed);
  const seen = new Set<number>();
  while (seen.size < want) seen.add(Math.floor(r() * n));
  return [...seen].sort((a, b) => a - b);
}

export interface ArmPlan {
  /** 0 = answered, 1 = failed. Length OFFERED. */
  fail: Uint8Array;
  /** 1 = answered but the basket was charged a different amount. */
  wrong: Uint8Array;
  /** failedBy[i] = failures among the first i requests (length OFFERED + 1). */
  failedBy: Int32Array;
  wrongBy: Int32Array;
}

function plan(failIdx: number[], wrongIdx: number[]): ArmPlan {
  const fail = new Uint8Array(OFFERED);
  const wrong = new Uint8Array(OFFERED);
  failIdx.forEach((i) => (fail[i] = 1));
  wrongIdx.forEach((i) => (wrong[i] = 1));
  const failedBy = new Int32Array(OFFERED + 1);
  const wrongBy = new Int32Array(OFFERED + 1);
  for (let i = 0; i < OFFERED; i++) {
    failedBy[i + 1] = (failedBy[i] ?? 0) + (fail[i] ?? 0);
    wrongBy[i + 1] = (wrongBy[i] ?? 0) + (wrong[i] ?? 0);
  }
  return { fail, wrong, failedBy, wrongBy };
}

const SEED_BROKEN = 11; // B and C run the same broken release on the same requests, so they fail on the same ones
const SEED_F_FAIL = 29;
const SEED_F_WRONG = 31;

export const CANDIDATES: CandKey[] = ["v1r", "v2fix"];

export const PLANS: Record<CandKey, Record<ArmKey, ArmPlan>> = Object.fromEntries(
  CANDIDATES.map((c) => {
    const a = data.candidates[c].arms;
    return [
      c,
      {
        B: plan(pick(OFFERED, a.B.failed, SEED_BROKEN), []),
        C: plan(pick(OFFERED, a.C.failed, SEED_BROKEN), []),
        F: plan(pick(OFFERED, a.F.failed, SEED_F_FAIL), pick(OFFERED, a.F.discrepancies, SEED_F_WRONG)),
      },
    ];
  }),
) as Record<CandKey, Record<ArmKey, ArmPlan>>;

export const ARM_ORDER: ArmKey[] = ["B", "C", "F"];

export const ARM_NAME: Record<ArmKey, { title: string; sub: string }> = {
  B: { title: "Broken release", sub: "the release that caused the incident" },
  C: { title: "Control", sub: "the broken release again, to measure noise" },
  F: { title: "Candidate", sub: "the fix being checked" },
};

export { mulberry32 };
