import React from "react";

const colors = {
  "Evidenced": "green",
  "Partially Evidenced": "amber",
  "Not Evidenced": "red",
  awaiting_review: "amber",
  assessment: "blue",
  completed: "green",
  processing: "blue",
  manual_review: "red",
  failed: "red",
  approved: "green",
  pending: "amber",
  pending_approval: "amber",
  submitted: "blue",
  verified: "green",
  rejected: "red",
  sent: "green",
  created: "slate",
  screening: "blue",
  shortlist: "green",
  shortlisted: "green",
  selected: "green",
  applied: "blue",
  interview: "blue",
  onboarding: "blue",
  joined: "green",
  hold: "amber",
  reject: "red",
  accept: "green",
  override: "amber",
  success: "green",
  error: "red",
};

const labels = {
  applied: "Applied",
  awaiting_review: "Awaiting review",
  manual_review: "Needs attention",
  shortlist: "Shortlist for next round",
  shortlisted: "Shortlisted",
  selected: "Selected",
  screening: "Screening",
  reject: "Rejected",
  rejected: "Rejected",
  interview: "Interview",
  hold: "On hold",
  pending_approval: "Pending approval",
  changes_requested: "Changes requested",
  not_started: "Not started",
  in_person: "In person",
  completed: "Decision recorded",
  processing: "Processing",
};

export default function StatusBadge({ value }) {
  const tone = colors[value] || "slate";
  const text = labels[value] || String(value || "—").replaceAll("_", " ");
  return <span className={`badge ${tone}`}>{text}</span>;
}
