const escapeRegExp = (value) => value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/**
 * Split text into plain and highlighted segments without relying on RegExp.lastIndex.
 * Short terms use word boundaries so "api" does not highlight inside "capital".
 */
export function highlightSegments(text = "", terms = []) {
  const source = String(text);
  const cleanTerms = [...new Set(
    terms
      .map((term) => String(term || "").trim())
      .filter(Boolean)
      .sort((a, b) => b.length - a.length),
  )];
  if (!source || !cleanTerms.length) return source ? [{ text: source, highlighted: false }] : [];

  const alternatives = cleanTerms.map((term) => {
    const escaped = escapeRegExp(term);
    return `(?<![a-z0-9])${escaped}(?![a-z0-9])`;
  });
  const pattern = new RegExp(`(${alternatives.join("|")})`, "gi");
  const matches = [...source.matchAll(pattern)];
  if (!matches.length) return [{ text: source, highlighted: false }];

  const segments = [];
  let cursor = 0;
  matches.forEach((match, index) => {
    const start = match.index ?? 0;
    if (start > cursor) {
      segments.push({ text: source.slice(cursor, start), highlighted: false });
    }
    segments.push({ text: match[0], highlighted: true });
    cursor = start + match[0].length;
    if (index === matches.length - 1 && cursor < source.length) {
      segments.push({ text: source.slice(cursor), highlighted: false });
    }
  });
  return segments;
}

export function hasHighlightMatch(text = "", terms = []) {
  return highlightSegments(text, terms).some((segment) => segment.highlighted);
}
