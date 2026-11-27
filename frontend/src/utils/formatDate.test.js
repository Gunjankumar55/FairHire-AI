import test from "node:test";
import assert from "node:assert/strict";
import { candidateReference, formatIST } from "./formatDate.js";

test("formats timestamps in India Standard Time", () => {
  assert.match(formatIST("2024-01-01T00:00:00Z"), /05:30:00/);
  assert.match(formatIST("2024-01-01T00:00:00Z"), /IST$/);
});

test("uses a short candidate reference in reviewer labels", () => {
  assert.equal(candidateReference("CAND-001"), "C1");
  assert.equal(candidateReference(""), "");
});
