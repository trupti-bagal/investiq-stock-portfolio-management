import assert from "node:assert/strict";
import { greetingForUser, greetingPhrase, indiaHour } from "./greeting.js";

const cases = [
  ["2026-11-27T00:00:00Z", "Good morning"],
  ["2026-11-27T08:00:00Z", "Good afternoon"],
  ["2026-11-27T12:00:00Z", "Good evening"],
  ["2026-11-27T16:00:00Z", "Good night"],
  ["2026-11-26T20:00:00Z", "Good night"],
];

for (const [instant, phrase] of cases) {
  const now = new Date(instant);
  assert.equal(indiaHour(now), Number(new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Kolkata", hour: "2-digit", hourCycle: "h23",
  }).format(now)));
  assert.equal(greetingPhrase(now), phrase, `${instant} should be ${phrase}`);
}

assert.equal(
  greetingForUser({ name: "Test User", username: "ignored" }, new Date("2026-11-27T00:00:00Z")),
  "Good morning, Test User!",
);
assert.equal(
  greetingForUser({ username: "trupti" }, new Date("2026-11-27T08:00:00Z")),
  "Good afternoon, trupti!",
);
console.log(`greeting: ${cases.length + 2} assertions passed`);
