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
  created: "slate",
  screening: "blue",
  shortlist: "green",
  interview: "blue",
  hold: "amber",
  reject: "red",
  accept: "green",
  override: "amber",
  success: "green",
  error: "red",
};

const labels = {
  awaiting_review: "Awaiting review",
  manual_review: "Needs attention",
  shortlist: "Shortlist for next round",
  assessment: "Assessment given",
  reject: "Rejected",
  interview: "Interview",
  hold: "On hold",
  completed: "Decision recorded",
  processing: "Processing",
};

export default function StatusBadge({ value }) {
  const tone = colors[value] || "slate";
  const text = labels[value] || String(value || "—").replaceAll("_", " ");
  return <span className={`badge ${tone}`}>{text}</span>;
}
