export const DECISION_REASONS = [
  "Meets the role requirements",
  "Relevant experience and skills match",
  "Some role requirements are not met",
  "Required skills were not evidenced",
  "Less experience than the role needs",
  "Criteria are not met",
  "Role requirements have changed",
  "Opening is no longer available",
  "Candidate withdrew",
  "Other reason",
];

export function decisionRationale(reason, notes = "") {
  return [reason, notes.trim()].filter(Boolean).join(" — ");
}
