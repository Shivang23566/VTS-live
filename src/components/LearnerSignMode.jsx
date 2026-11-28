import { useEffect, useRef, useState } from "react";
import { fetchGestureHealth, recognizeGesture } from "../lib/gestureApi";
import {
  chooseRecordingMimeType,
  getActiveMediaStream,
  stopMediaStream,
  waitForCaptureDelay,
} from "../lib/gestureCapture";

const COUNTDOWN_SECONDS = 3;
const SIGN_DURATION_MS = 4000;

function isAbort(error) {
  return error?.name === "AbortError";
}

export default function LearnerSignMode() {
  const videoRef = useRef(null);
  const streamRef = useRef(null);
  const cameraRequestRef = useRef(false);
  const recorderRef = useRef(null);
  const captureControllerRef = useRef(null);
  const mountedRef = useRef(true);
  const [service, setService] = useState(null);
  const [serviceError, setServiceError] = useState("");
  const [cameraReady, setCameraReady] = useState(false);
  const [cameraStarting, setCameraStarting] = useState(false);
  const [capturing, setCapturing] = useState(false);
  const [captureStatus, setCaptureStatus] = useState("");
  const [error, setError] = useState("");
  const [lastResult, setLastResult] = useState(null);
  const [transcript, setTranscript] = useState("");

  useEffect(() => {
    mountedRef.current = true;
    const controller = new AbortController();
    fetchGestureHealth(fetch, controller.signal)
      .then((health) => {
        if (mountedRef.current) setService(health);
      })
      .catch((serviceFailure) => {
        if (mountedRef.current && !isAbort(serviceFailure)) setServiceError(serviceFailure.message);
      });

    return () => {
      mountedRef.current = false;
      controller.abort();
      captureControllerRef.current?.abort();
      if (recorderRef.current?.state === "recording") recorderRef.current.stop();
      stopMediaStream(streamRef.current);
      streamRef.current = null;
    };
  }, []);

  const enableCamera = async () => {
    if (cameraRequestRef.current) return;
    cameraRequestRef.current = true;
    setCameraStarting(true);
    setError("");
    if (!service) {
      setError("The local gesture model is not ready.");
      cameraRequestRef.current = false;
      setCameraStarting(false);
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia) {
      setError("This browser does not support camera access. Use a current version of Chrome or Edge.");
      cameraRequestRef.current = false;
      setCameraStarting(false);
      return;
    }

    try {
      const stream = await getActiveMediaStream(
        () => navigator.mediaDevices.getUserMedia({
          audio: false,
          video: {
            facingMode: "user",
            width: { ideal: 640 },
            height: { ideal: 480 },
            frameRate: { ideal: 24, max: 30 },
          },
        }),
        () => mountedRef.current,
      );
      if (!stream) return;
      streamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
      }
      if (!mountedRef.current) {
        stopMediaStream(stream);
        streamRef.current = null;
        return;
      }
      setCameraReady(true);
    } catch (cameraError) {
      if (!mountedRef.current) return;
      stopMediaStream(streamRef.current);
      streamRef.current = null;
      setCameraReady(false);
      setError(cameraError.name === "NotAllowedError"
        ? "Camera permission was denied. Allow camera access in the browser to sign."
        : `Could not start the camera: ${cameraError.message}`);
    } finally {
      cameraRequestRef.current = false;
      if (mountedRef.current) setCameraStarting(false);
    }
  };

  const stopCamera = () => {
    captureControllerRef.current?.abort();
    captureControllerRef.current = null;
    if (recorderRef.current?.state === "recording") recorderRef.current.stop();
    recorderRef.current = null;
    stopMediaStream(streamRef.current);
    streamRef.current = null;
    setCameraReady(false);
    setCaptureStatus("");
  };

  const captureSign = async () => {
    if (!streamRef.current || !service || capturing) return;
    if (typeof window.MediaRecorder !== "function") {
      setError("This browser cannot record a camera clip. Use a current version of Chrome or Edge.");
      return;
    }

    setError("");
    setLastResult(null);
    setCapturing(true);
    const controller = new AbortController();
    captureControllerRef.current = controller;
    const mimeType = chooseRecordingMimeType(window.MediaRecorder);
    const recorderOptions = mimeType ? { mimeType } : undefined;
    const chunks = [];
    let recording;

    try {
      const recorder = new window.MediaRecorder(streamRef.current, recorderOptions);
      recorderRef.current = recorder;
      recording = new Promise((resolve, reject) => {
        recorder.ondataavailable = (event) => {
          if (event.data.size) chunks.push(event.data);
        };
        recorder.onerror = () => reject(new Error("The browser could not record this sign."));
        recorder.onstop = () => resolve(new Blob(chunks, { type: recorder.mimeType || mimeType }));
      });
      recording.catch(() => {});

      for (let remaining = COUNTDOWN_SECONDS; remaining > 0; remaining -= 1) {
        setCaptureStatus(`Starting in ${remaining}…`);
        await waitForCaptureDelay(1000, controller.signal);
      }

      setCaptureStatus("Recording one sign. Keep your hands in view.");
      recorder.start(250);
      await waitForCaptureDelay(SIGN_DURATION_MS, controller.signal);
      if (recorder.state === "recording") recorder.stop();

      const clip = await recording;
      if (!clip.size) throw new Error("The browser recorded an empty clip. Please try again.");
      if (clip.size > service.max_video_bytes) {
        throw new Error("The captured video is too large. Move closer to the camera and try again.");
      }

      setCaptureStatus("Recognizing the sign on this device…");
      const result = await recognizeGesture(clip, fetch, controller.signal);
      if (!mountedRef.current) return;

      setLastResult(result);
      if (result.accepted) {
        setTranscript((current) => current.trim()
          ? `${current.trim()} ${result.label}`
          : result.label);
        setCaptureStatus(`${result.label} added to the text.`);
      } else {
        setCaptureStatus("No confident match. Try signing again.");
      }
    } catch (captureError) {
      if (mountedRef.current) {
        setCaptureStatus(isAbort(captureError) ? "Capture cancelled." : "");
        if (!isAbort(captureError)) setError(captureError.message);
      }
    } finally {
      recorderRef.current = null;
      captureControllerRef.current = null;
      if (mountedRef.current) setCapturing(false);
    }
  };

  const speakTranscript = () => {
    if (!transcript.trim()) return;
    if (!window.speechSynthesis || typeof window.SpeechSynthesisUtterance !== "function") {
      setError("Speech output is not available in this browser. The recognized text remains on screen.");
      return;
    }
    window.speechSynthesis.cancel();
    const utterance = new window.SpeechSynthesisUtterance(transcript);
    utterance.lang = "en-US";
    window.speechSynthesis.speak(utterance);
  };

  return (
    <section className="learner-sign-mode" aria-labelledby="learner-sign-heading">
      <header className="learner-sign-header">
        <div>
          <p className="eyebrow">Learner to class</p>
          <h2 id="learner-sign-heading">Sign to text</h2>
        </div>
        <p>ASL · one isolated greeting per capture</p>
      </header>

      <p className="gesture-disclosure">
        This experimental model recognizes nine trained greeting phrases only. It can misclassify
        other signs and does not translate ASL grammar. Check the text before sharing or speaking it.
      </p>
      <p className="gesture-privacy">
        Camera access starts only when you choose Enable camera. Each four-second capture is sent
        to the Python service on this same device for recognition and is not retained after the request.
      </p>

      {serviceError && <p className="gesture-error" role="alert">{serviceError}</p>}
      {error && <p className="gesture-error" role="alert">{error}</p>}

      <div className="gesture-workspace">
        <div className="gesture-camera-panel">
          <video ref={videoRef} className="gesture-camera" autoPlay muted playsInline aria-label="Learner sign camera preview" />
          {!cameraReady && <p className="gesture-camera-placeholder">Camera preview appears here after permission is granted.</p>}
          <div className="gesture-controls">
            {!cameraReady ? (
              <button className="button primary" disabled={!service || Boolean(serviceError) || cameraStarting} onClick={enableCamera}>
                {cameraStarting ? "Starting camera…" : "Enable camera"}
              </button>
            ) : (
              <>
                <button className="button primary" disabled={capturing} onClick={captureSign}>
                  {capturing ? "Capturing…" : "Capture one sign"}
                </button>
                <button className="button secondary" onClick={stopCamera}>Turn camera off</button>
              </>
            )}
          </div>
        </div>

        <div className="gesture-result-panel">
          <p className="eyebrow">Recognized text</p>
          {lastResult && (
            <p className={lastResult.accepted ? "gesture-match" : "gesture-no-match"} role="status">
              {lastResult.accepted
                ? `Latest match: ${lastResult.label} (${Math.round(lastResult.confidence * 100)}% model confidence)`
                : `No text added (${Math.round(lastResult.confidence * 100)}% model confidence)`}
            </p>
          )}
          <label htmlFor="learner-sign-transcript">Review and edit before sharing
            <textarea
              id="learner-sign-transcript"
              value={transcript}
              onChange={(event) => setTranscript(event.target.value)}
              placeholder="Accepted signs will appear here."
              rows={5}
            />
          </label>
          <div className="gesture-output-controls">
            <button className="button secondary" disabled={!transcript.trim()} onClick={speakTranscript}>
              Speak text
            </button>
            <button className="button secondary" disabled={!transcript} onClick={() => setTranscript("")}>
              Clear text
            </button>
          </div>
          <p className="gesture-status" role="status">
            {captureStatus || (service ? `Model ready · ${service.vocabulary.length} trained labels` : "Checking local model…")}
          </p>
        </div>
      </div>
    </section>
  );
}
