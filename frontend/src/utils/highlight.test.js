import test from "node:test";
import assert from "node:assert/strict";
import { hasHighlightMatch, highlightSegments } from "./highlight.js";

test("highlights every repeated criterion term", () => {
  const segments = highlightSegments("Python API and Python again", ["python", "api"]);
  const highlighted = segments.filter((segment) => segment.highlighted).map((segment) => segment.text);
  assert.deepEqual(highlighted, ["Python", "API", "Python"]);
  assert.equal(segments.map((segment) => segment.text).join(""), "Python API and Python again");
});

test("does not highlight a short term inside another word", () => {
  const segments = highlightSegments("Capital growth and API design", ["api"]);
  const highlighted = segments.filter((segment) => segment.highlighted).map((segment) => segment.text);
  assert.deepEqual(highlighted, ["API"]);
});

test("escapes regular-expression characters in terms", () => {
  const segments = highlightSegments("Uses C++ and C#", ["c++", "c#"]);
  const highlighted = segments.filter((segment) => segment.highlighted).map((segment) => segment.text);
  assert.deepEqual(highlighted, ["C++", "C#"]);
});

test("returns plain text when there are no matching terms", () => {
  assert.deepEqual(highlightSegments("Python", ["sql"]), [{ text: "Python", highlighted: false }]);
});

test("reports whether a chunk contains any exact criterion term", () => {
  assert.equal(hasHighlightMatch("Build REST services", ["rest", "api"]), true);
  assert.equal(hasHighlightMatch("Build backend services", ["rest", "api"]), false);
});
