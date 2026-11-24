import React from "react";

const colors = {
  "Evidenced": "green",
  "Partially Evidenced": "amber",
  "Not Evidenced": "red",
  awaiting_review: "amber",
  completed: "green",
  processing: "blue",
  manual_review: "red",
  failed: "red",
  approved: "green",
  pending: "amber",
  created: "slate",
};

export default function StatusBadge({ value }) {
  const tone = colors[value] || "slate";
  return <span className={`badge ${tone}`}>{String(value || "—").replaceAll("_", " ")}</span>;
}
