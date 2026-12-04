// The decision pipeline as a state machine. Pure, so every reachable state is listed here and nothing else can happen.
//
//   idle -> detect -> localize -> predict -> replay -> decide --VERIFIED_REPLAY--> done
//                                                          \--REFUSED--> child -> (round + 1) detect -> ...
//
// Which way `decide` goes is read from the recorded run (data.rounds), never chosen in the UI.
import data from "../data";

export type Phase = "idle" | "detect" | "localize" | "predict" | "replay" | "decide" | "child" | "done";
export interface PipeState {
  round: number;
  phase: Phase;
}
export type PipeAction = { type: "next" } | { type: "reset" };

export const STEP_ORDER = ["detect", "localize", "predict", "replay", "decide"] as const;
export type StepId = (typeof STEP_ORDER)[number];

export const INITIAL: PipeState = { round: 1, phase: "idle" };

export function reducePipeline(s: PipeState, a: PipeAction): PipeState {
  if (a.type === "reset") return INITIAL;
  switch (s.phase) {
    case "idle":
      return { ...s, phase: "detect" };
    case "detect":
    case "localize":
    case "predict":
    case "replay":
      return { ...s, phase: STEP_ORDER[STEP_ORDER.indexOf(s.phase) + 1] as StepId };
    case "decide": {
      const r = data.rounds[s.round - 1];
      if (r?.decision === "VERIFIED_REPLAY") return { ...s, phase: "done" };
      // refused or inconclusive: a child incident opens if a further round was recorded; otherwise the recording ends here
      return data.rounds[s.round] ? { ...s, phase: "child" } : { ...s, phase: "done" };
    }
    case "child":
      return { round: s.round + 1, phase: "detect" };
    case "done":
      return s;
  }
}

/** done: finished in this round. now: the step the run is on. todo: not reached yet. */
export function stepStatus(s: PipeState, id: StepId): "done" | "now" | "todo" {
  if (s.phase === "idle") return "todo";
  if (s.phase === "child" || s.phase === "done") return "done";
  const here = STEP_ORDER.indexOf(s.phase);
  const i = STEP_ORDER.indexOf(id);
  return i < here ? "done" : i === here ? "now" : "todo";
}

export function nextLabel(s: PipeState): string {
  switch (s.phase) {
    case "idle":
      return "Start the incident";
    case "decide":
      return "See the decision";
    case "child":
      return "Try the next candidate";
    case "done":
      return "Finished";
    default:
      return "Next step";
  }
}
