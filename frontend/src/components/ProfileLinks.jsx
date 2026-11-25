import React from "react";

const LABELS = { github: "GitHub", linkedin: "LinkedIn", leetcode: "LeetCode", portfolio: "Portfolio" };

export default function ProfileLinks({ links = [], compact = false }) {
  if (!links || !links.length) return null;
  return (
    <div className="profile-links">
      {links.map((link) => (
        <a
          key={`${link.type}-${link.url}`}
          className="profile-link"
          href={link.url}
          target="_blank"
          rel="noreferrer noopener"
          title={link.url}
          onClick={(e) => e.stopPropagation()}
        >
          {LABELS[link.type] || "Link"}
          {!compact && <span className="arrow">↗</span>}
        </a>
      ))}
    </div>
  );
}
