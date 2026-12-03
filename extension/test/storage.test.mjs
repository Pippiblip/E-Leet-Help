import assert from "node:assert/strict";
import { build } from "esbuild";
import test, { afterEach, beforeEach } from "node:test";
import { fileURLToPath } from "node:url";

const storageEntry = fileURLToPath(new URL("../src/content/storage.ts", import.meta.url));
const storageBuild = await build({
  entryPoints: [storageEntry],
  bundle: true,
  format: "esm",
  platform: "node",
  define: { __FLASK_BASE_URL__: JSON.stringify("http://127.0.0.1:5000") },
  write: false,
});
const storageSource = storageBuild.outputFiles[0].text;
const storage = await import(`data:text/javascript;base64,${Buffer.from(storageSource).toString("base64")}`);

const DAY = 24 * 60 * 60 * 1000;
const NOW = 1_800_000_000_000;
let stored;
const realDateNow = Date.now;

globalThis.chrome = {
  storage: {
    local: {
      async get(key) {
        if (key === null) return { ...stored };
        return Object.hasOwn(stored, key) ? { [key]: stored[key] } : {};
      },
      async set(values) {
        Object.assign(stored, values);
      },
    },
  },
};

beforeEach(() => {
  stored = {};
  Date.now = () => NOW;
});

afterEach(() => {
  Date.now = realDateNow;
});

function result(submissionId, values, confidences = ["high", "high", "high"]) {
  const keys = ["quality", "readability", "concept"];
  return {
    submission_id: submissionId,
    scores: Object.fromEntries(keys.map((key, index) => [key, {
      value: values[index],
      confidence: confidences[index],
    }])),
    hint: null,
  };
}

test("a score at the adjustable threshold schedules review regardless of confidence", async () => {
  assert.equal((await storage.getSettings()).threshold, 5);
  await storage.updateReview(
    "two-sum",
    "Two Sum",
    result("first", [8, 6, 9], ["high", "disputed", "high"]),
    6,
  );

  const [review] = await storage.getReviews();
  assert.equal(review.lowest_score, 6);
  assert.equal(review.step, 0);
  assert.equal(review.due_at, NOW + DAY);
});

test("successful re-attempts advance through the fixed 1, 3, 7, and 21 day ladder", async () => {
  await storage.updateReview("two-sum", "Two Sum", result("low", [5, 8, 9]), 5);
  assert.equal((await storage.getReviews())[0].due_at, NOW + DAY);

  for (const [step, days] of [[1, 3], [2, 7], [3, 21]]) {
    await storage.updateReview(
      "two-sum",
      "Two Sum",
      result(`success-${step}`, [8, 9, 10], ["disputed", "low", "disputed"]),
      5,
    );
    const [review] = await storage.getReviews();
    assert.equal(review.step, step);
    assert.equal(review.due_at, NOW + days * DAY);
  }

  await storage.updateReview("two-sum", "Two Sum", result("complete", [8, 9, 10]), 5);
  assert.deepEqual(await storage.getReviews(), []);
});

test("any low score resets an advanced review to the one-day rung", async () => {
  await chrome.storage.local.set({
    reviews: [{
      submission_id: "previous",
      slug: "two-sum",
      title: "Two Sum",
      due_at: NOW + 7 * DAY,
      step: 2,
      lowest_score: 7,
      hint: null,
    }],
  });

  await storage.updateReview(
    "two-sum",
    "Two Sum",
    result("low-again", [9, 5, 8], ["high", "disputed", "high"]),
    5,
  );

  const [review] = await storage.getReviews();
  assert.equal(review.lowest_score, 5);
  assert.equal(review.step, 0);
  assert.equal(review.due_at, NOW + DAY);
});
