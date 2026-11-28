import test from "node:test";
import assert from "node:assert/strict";
import { fetchGestureHealth, recognizeGesture } from "../src/lib/gestureApi.js";
import { getActiveMediaStream, stopMediaStream } from "../src/lib/gestureCapture.js";

const health = {
  status: "ok",
  api_version: 1,
  sign_language: "asl",
  model_version: "combined-lstm-v1",
  vocabulary: ["Hello", "Thank you"],
  max_video_bytes: 16 * 1024 * 1024,
};

function response(body, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  };
}

test("gesture health requires the expected local ASL model contract", async () => {
  const result = await fetchGestureHealth(async (url) => {
    assert.equal(url, "/api/gesture/v1/health");
    return response(health);
  });

  assert.deepEqual(result, health);
});

test("gesture health reports a clear service-unavailable error", async () => {
  await assert.rejects(
    fetchGestureHealth(async () => response({ detail: "offline" }, 503)),
    /Local gesture inference service is unavailable/,
  );
});

test("gesture prediction submits an in-memory video and validates accepted text", async () => {
  const clip = new Blob(["capture"], { type: "video/webm" });
  const payload = {
    request_id: "request-1",
    api_version: 1,
    sign_language: "asl",
    model_version: "combined-lstm-v1",
    accepted: true,
    label: "Hello",
    confidence: 0.82,
    reason: null,
  };
  const result = await recognizeGesture(clip, async (url, options) => {
    assert.equal(url, "/api/gesture/v1/predict");
    assert.equal(options.method, "POST");
    assert.equal(options.headers["Content-Type"], "video/webm");
    assert.equal(options.body, clip);
    return response(payload);
  });

  assert.deepEqual(result, payload);
});

test("gesture prediction rejects malformed and success-shaped error responses", async () => {
  const clip = new Blob(["capture"], { type: "video/webm" });
  await assert.rejects(
    recognizeGesture(clip, async () => response({
      api_version: 1,
      sign_language: "asl",
      accepted: false,
      label: "Hello",
      confidence: 0.31,
    })),
    /invalid prediction response/,
  );
  await assert.rejects(
    recognizeGesture(clip, async () => response({ detail: "The capture is too short." }, 422)),
    /The capture is too short/,
  );
});

test("stopping learner camera releases every media track", () => {
  const stopped = [];
  const stream = {
    getTracks: () => [
      { stop: () => stopped.push("video") },
      { stop: () => stopped.push("audio") },
    ],
  };

  stopMediaStream(stream);

  assert.deepEqual(stopped, ["video", "audio"]);
  assert.doesNotThrow(() => stopMediaStream(null));
});

test("a camera stream resolving after the learner leaves is stopped immediately", async () => {
  let active = true;
  let resolveStream;
  const stopped = [];
  const pendingStream = new Promise((resolve) => { resolveStream = resolve; });
  const streamPromise = getActiveMediaStream(() => pendingStream, () => active);

  active = false;
  resolveStream({ getTracks: () => [{ stop: () => stopped.push("video") }] });

  assert.equal(await streamPromise, null);
  assert.deepEqual(stopped, ["video"]);
});
