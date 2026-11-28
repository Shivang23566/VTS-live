const HEALTH_URL = "/api/gesture/v1/health";
const PREDICT_URL = "/api/gesture/v1/predict";

async function readJson(response) {
  try {
    return await response.json();
  } catch {
    throw new Error("The local gesture service returned an invalid response.");
  }
}

function isGestureHealth(value) {
  return value
    && value.status === "ok"
    && value.api_version === 1
    && value.sign_language === "asl"
    && typeof value.model_version === "string"
    && Array.isArray(value.vocabulary)
    && value.vocabulary.length > 0
    && Number.isSafeInteger(value.max_video_bytes)
    && value.max_video_bytes > 0;
}

function isGesturePrediction(value) {
  if (
    !value
    || value.api_version !== 1
    || value.sign_language !== "asl"
    || typeof value.model_version !== "string"
    || typeof value.request_id !== "string"
    || typeof value.accepted !== "boolean"
    || !Number.isFinite(value.confidence)
    || value.confidence < 0
    || value.confidence > 1
  ) return false;

  if (value.accepted) {
    return typeof value.label === "string" && value.label.trim().length > 0 && value.reason === null;
  }
  return value.label === null && value.reason === "low_confidence";
}

export async function fetchGestureHealth(fetcher = fetch, signal) {
  let response;
  try {
    response = await fetcher(HEALTH_URL, { signal });
  } catch (error) {
    if (error?.name === "AbortError") throw error;
    throw new Error("Local gesture inference service is unavailable. Start the local VTS-live app and try again.");
  }
  if (!response.ok) {
    throw new Error("Local gesture inference service is unavailable. Start the local VTS-live app and try again.");
  }

  const health = await readJson(response);
  if (!isGestureHealth(health)) {
    throw new Error("The local gesture service returned an unsupported model contract.");
  }
  return health;
}

export async function recognizeGesture(video, fetcher = fetch, signal) {
  if (!(video instanceof Blob) || !["video/webm", "video/mp4"].includes(video.type.split(";", 1)[0])) {
    throw new Error("Record a WebM or MP4 video before requesting recognition.");
  }

  let response;
  try {
    response = await fetcher(PREDICT_URL, {
      method: "POST",
      headers: { "Content-Type": video.type },
      body: video,
      signal,
    });
  } catch (error) {
    if (error?.name === "AbortError") throw error;
    throw new Error("Could not reach the local gesture inference service.");
  }

  const payload = await readJson(response);
  if (!response.ok) {
    throw new Error(typeof payload.detail === "string" ? payload.detail : `Gesture request failed (${response.status}).`);
  }
  if (!isGesturePrediction(payload)) {
    throw new Error("The local gesture service returned an invalid prediction response.");
  }
  return payload;
}
