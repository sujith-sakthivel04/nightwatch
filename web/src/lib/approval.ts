// The approve-and-apply path as a state machine. This is a walkthrough on a simulated runtime: nothing here talks to a database.
// Each transition and refusal mirrors a rule written in db/migrations/025_executor.sql, nightwatch/executor.py and docs/ARCHITECTURE.md.
export type Stage = "verified" | "approved" | "applied" | "reverted" | "quarantined";
export type Scenario = "healthy" | "unhealthy" | "rollback_fails";
export type Role = "agent" | "operator" | "executor";
export type ApprovalAction = { type: "approve" } | { type: "execute"; scenario: Scenario } | { type: "reset" };

export function reduceApproval(s: Stage, a: ApprovalAction): Stage {
  switch (a.type) {
    case "reset":
      return "verified";
    case "approve":
      return s === "verified" ? "approved" : s;
    case "execute":
      if (s !== "approved") return s;
      return a.scenario === "healthy" ? "applied" : a.scenario === "unhealthy" ? "reverted" : "quarantined";
  }
}

export const ENDED = (s: Stage) => s === "applied" || s === "reverted" || s === "quarantined";

/** The role whose action comes next. After the apply has ended, the executor is where it stopped. */
export function nextActor(s: Stage): Role {
  return s === "verified" ? "operator" : "executor";
}

export const SCENARIOS: { key: Scenario; label: string }[] = [
  { key: "healthy", label: "Health check passes" },
  { key: "unhealthy", label: "Health check fails, rollback proven" },
  { key: "rollback_fails", label: "Health check fails, rollback not proven" },
];
