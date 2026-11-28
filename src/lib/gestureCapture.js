export function stopMediaStream(stream) {
  for (const track of stream?.getTracks?.() ?? []) {
    track.stop();
  }
}

export async function getActiveMediaStream(requestStream, isActive) {
  const stream = await requestStream();
  if (isActive()) return stream;
  stopMediaStream(stream);
  return null;
}

export function chooseRecordingMimeType(MediaRecorderClass = window.MediaRecorder) {
  const candidates = [
    "video/webm;codecs=vp8",
    "video/webm",
    "video/mp4",
  ];
  return candidates.find((mimeType) => MediaRecorderClass.isTypeSupported(mimeType)) ?? "";
}

export function waitForCaptureDelay(milliseconds, signal) {
  return new Promise((resolve, reject) => {
    if (signal.aborted) {
      reject(new DOMException("Capture cancelled.", "AbortError"));
      return;
    }

    const onAbort = () => {
      clearTimeout(timer);
      reject(new DOMException("Capture cancelled.", "AbortError"));
    };
    const timer = setTimeout(() => {
      signal.removeEventListener("abort", onAbort);
      resolve();
    }, milliseconds);
    signal.addEventListener("abort", onAbort, { once: true });
  });
}
