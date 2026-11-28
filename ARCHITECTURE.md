# ShikshaSign Live — Integrated System Architecture

## 1. Product scope and current status

ShikshaSign Live is a browser-based classroom accessibility prototype with two
independent communication directions and a retained legacy lesson mode:

| Mode | Input | Output | Status |
| --- | --- | --- | --- |
| Teacher speech-to-sign | Teacher speech, English or Hindi | Live captions and an experimental ASL avatar | Local Python animation service; existing Render deployment |
| Learner sign-to-text | One learner-signed four-second clip | Editable text and optional user-triggered English speech | Experimental nine-label classifier; same-device service only |
| ISL video library | Teacher speech or typed transcript | Approved, title-matched ISL video clips and captions | Legacy deterministic phrase matcher |

These are separate modes, not a single universal sign-language translator. ASL
and ISL are distinct languages and their assets, vocabularies, and models must
not be mixed or silently relabeled. Switching modes must stop camera tracks,
cancel queued animation, and prevent stale results from the previous mode.

The learner mode is **isolated-sign recognition**, not continuous signing,
sentence translation, or a validated out-of-vocabulary detector. It must not be
marketed as an assistive replacement for a qualified interpreter.

## 2. Context and service topology

```mermaid
flowchart LR
  Browser[React classroom UI]
  Speech[Browser speech recognition]
  Captions[Live captions]
  AnimationAPI[Python 3.11 animation API :8000]
  GestureAPI[Python 3.12 local gesture API :8001]
  Vite[Vite development server :5173]
  ASLDB[(SQLite ASL landmark library)]
  Weights[(LSTM checkpoint + label map)]
  TTS[Browser speech synthesis]
  ISL[Approved local ISL video catalogue]

  Browser --> Speech
  Speech --> Captions
  Speech -->|final text / WebSocket| AnimationAPI
  AnimationAPI --> ASLDB
  AnimationAPI -->|ordered landmark frames| Browser
  Browser -->|camera permission + one video clip| GestureAPI
  GestureAPI --> Weights
  GestureAPI -->|label + confidence| Browser
  Browser -->|user clicks Speak text| TTS
  Speech -->|legacy exact phrase matcher| ISL
  Vite -->|/api and /ws| AnimationAPI
  Vite -->|/api/gesture| GestureAPI
```

In the local development profile, the Vite server and both Python services run
on the same computer. The gesture process binds only to `127.0.0.1`; its API also rejects non-loopback `Host`
header values and non-local prediction origins. These headers are additional
checks, not a substitute for loopback binding or authentication. Vite routes
the `/api/gesture` prefix to port 8001 before the general `/api` route to port
8000. The services do not share model runtimes, request queues, or session data.

## 3. Repository boundaries

```text
VTS-live/
├── src/
│   ├── App.jsx                         # Classroom mode selection and composition
│   ├── components/LearnerSignMode.jsx  # Camera, isolated capture, text/TTS UX
│   ├── hooks/useSpeechRecognition.js   # Teacher microphone adapter
│   └── lib/
│       ├── animationStream.js          # Versioned teacher-animation protocol
│       ├── gestureApi.js               # Gesture health/prediction contract
│       └── gestureCapture.js           # Camera cleanup and capture timing
├── backend/
│   ├── app/                             # Python 3.11 teacher speech-to-sign API
│   ├── data/                            # Prepared local ASL landmark database
│   └── tests/                           # Animation API and data tests
├── velocity-transcript/
│   ├── gesture_service.py               # Local-only gesture API and model adapter
│   ├── preprocess_single.py             # Shared training/inference features
│   ├── train_baseline.py                # LSTM architecture
│   ├── models/                          # combined_lstm.pt and label_map.json
│   └── tests/test_gesture_service.py    # Service, limits, and preprocessing tests
├── scripts/dev.mjs                      # Starts/reuses all local services
├── vite.config.js                       # Local service proxies
├── ARCHITECTURE.md                      # This document
└── ANIMATION_ARCHITECTURE.md            # Detailed ASL avatar contract
```

The gesture service depends on the model project’s Python 3.12+ environment.
The existing animation service remains in its Python 3.11 environment; do not
install PyTorch, OpenCV, or MediaPipe into that environment as part of this
integration.

## 4. Teacher speech-to-sign flow

1. `useSpeechRecognition` converts browser speech events into interim and final
   transcripts. Interim text updates captions but is never translated.
2. `App` sends each final transcript to the animation WebSocket when the ASL
   avatar mode is selected, or to the deterministic local matcher in legacy ISL
   video mode.
3. The Python animation service converts supported English/Hindi text into
   bounded ASL gloss sequences, resolves all motions in the SQLite landmark
   library, and streams validated ordered frames. Unsupported words or missing
   motion produce a visible error/captions-only fallback.
4. The client validates protocol version, request identity, frame schema and
   order before rendering the articulated WebGL avatar. Stop, mode change, and
   disconnect cancellation prevent stale animation from replaying.
5. In legacy video mode, only reviewed dictionary entries can resolve to local
   MP4 assets. Transcript text never constructs a media path; unmatched speech
   continues to captions only.

See [ANIMATION_ARCHITECTURE.md](./ANIMATION_ARCHITECTURE.md) for the full frame
protocol, translation limits, storage format, smoothing and extension rules.

## 5. Learner isolated-sign flow

1. `LearnerSignMode` checks `GET /api/gesture/v1/health`. Camera access is not
   requested until the learner activates **Enable camera**.
2. The browser calls `getUserMedia` with video only (`audio: false`), displays a
   local preview, then waits three seconds and records one four-second sign with
   `MediaRecorder`.
3. The browser sends the in-memory WebM or MP4 clip to
   `POST /api/gesture/v1/predict`. It does not send audio, save the clip in
   browser storage, or automatically speak the result.
4. The Python 3.12 service enforces the loopback host and allowed local Vite
   origin, accepts only supported video media types, caps the request at 16 MiB,
   and writes it to a unique temporary directory. The directory is removed
   after inference or on error.
5. OpenCV decodes at most 240 frames; MediaPipe extracts two-hand 21-point
   landmarks. The shared preprocessing code wrist-centers and scale-normalizes
   each 63-value hand vector, concatenates left and right hands into 126 values
   per frame, resamples to 90 frames, and appends 126 velocity features. The
   LSTM input is therefore `[1, 90, 252]`.
6. CPU PyTorch inference applies softmax over the nine labels in
   `models/label_map.json`. Top confidence at or above 0.4 is returned as an
   accepted label; lower confidence returns no label and `low_confidence`.
7. Accepted labels append to an editable text area. The learner may correct the
   text, clear it, or click **Speak text** for browser-native English TTS.
   Turning the camera off, leaving the mode, or unmounting stops every media
   track and aborts active capture/request work.

### Gesture API contract (version 1)

Health:

```http
GET /api/gesture/v1/health
```

```json
{
  "status": "ok",
  "api_version": 1,
  "sign_language": "asl",
  "model_version": "combined-lstm-v1",
  "vocabulary": ["Alright", "Good Morning", "Good afternoon", "Good evening",
                 "Good night", "Hello", "How are you", "Pleased", "Thank you"],
  "max_video_bytes": 16777216
}
```

Prediction request uses a raw video body, not JSON or multipart:

```http
POST /api/gesture/v1/predict
Content-Type: video/webm
Origin: http://127.0.0.1:5173

<four-second WebM or MP4 bytes>
```

Response:

```json
{
  "request_id": "generated-uuid",
  "api_version": 1,
  "sign_language": "asl",
  "model_version": "combined-lstm-v1",
  "accepted": true,
  "label": "Hello",
  "confidence": 0.82,
  "reason": null
}
```

For low confidence, `accepted` is `false`, `label` is `null`, and `reason` is
`"low_confidence"`. Validation errors are returned with HTTP 400 (empty/invalid
request), 403 (non-local host or origin), 413 (size limit), 415 (unsupported
media type), or 422 (unreadable, too-short, or no-hands capture). Unexpected
inference failures are logged server-side and return a generic 503 response.
The service does not persist predictions or clips.

## 6. Model and data provenance

The learner mode is configured as **ASL** per the project owner's confirmation.
The current label map has nine phrase labels and the checked-in LSTM is
loadable with the checked-in model dimensions. However, the training config,
training script and experiment log in `velocity-transcript` still reference
`INCLUDE-Greetings-3word`. The [official INCLUDE record](https://data.niaid.nih.gov/resources?id=zenodo_4010759)
and [AI4Bharat project](https://github.com/AI4Bharat/INCLUDE) identify INCLUDE as
an Indian Sign Language (ISL) dataset. The repository does not currently contain
a model card or training manifest that proves the checked-in combined weights
were retrained using ASL data.

Therefore:

- The API/UI use ASL as the requested product target, but the current model's
  training-language provenance remains an unresolved release risk.
- Before external release or accuracy claims, verify the exact data used to
  create `combined_lstm.pt`, record dataset identity/version/license and model
  metrics in a manifest, and regenerate the label map/checkpoint if necessary.
- Do not redistribute raw training videos or claim rights based only on the
  fact that a dataset is publicly downloadable.
- The logged 0.439 test accuracy belongs to an experiment entry, not a verified
  evaluation of the currently loaded combined checkpoint. No acceptance
  threshold calibration, signer-independent generalization score, or
  out-of-vocabulary performance is claimed.

## 7. Privacy and security boundaries

- Camera permission is explicit, video-only, and limited to the learner mode.
- Gesture inference binds to loopback in the development launcher and validates
  both Host and Origin. It is not an authenticated or remotely deployable API.
- The request body is streamed to a temporary file only because OpenCV decodes
  video paths; the temporary directory is deleted after the request. No
  transcript/clip persistence or telemetry is implemented.
- The browser speaks only after a user action; no automatic audio is emitted.
- Size/frame limits reduce accidental or abusive local resource use, but this
  prototype is not a hardened public service.
- The existing Render deployment serves the teacher-facing app only. It does
  not install or expose the gesture API. Do not proxy learner clips to Render
  or another remote host without an explicit product/privacy review and consent
  design.

## 8. Local development and configuration

Required runtimes:

- Node.js and npm for Vite/React.
- Python 3.11 environment at `.venv` for the existing animation API.
- Python 3.12+ environment at `velocity-transcript/.venv` for PyTorch, OpenCV,
  MediaPipe, FastAPI and Uvicorn gesture inference.

One-time setup from the repository root in PowerShell:

```powershell
uv venv --python 3.11 .venv
uv pip install --python .venv/Scripts/python.exe -r requirements.txt pytest httpx
.venv/Scripts/python.exe -m backend.scripts.prepare_asl --download
uv sync --project velocity-transcript --python 3.12 --group dev
npm.cmd install
```

The ASL landmark preparation downloads its source archive once. The gesture
service uses the checked-in weights and does not need the training dataset for
inference. Then start the local system:

```powershell
npm.cmd run dev
```

The launcher starts/reuses the animation API on `127.0.0.1:8000`, starts/reuses
the gesture service on `127.0.0.1:8001`, waits for both health checks, and starts
Vite on `127.0.0.1:5173`. Ctrl+C stops child services owned by that launcher.
Health endpoints are `/api/health`, `/api/catalog`, and
`/api/gesture/v1/health`; the animation WebSocket is `/ws/animation`.

The root animation configuration uses `SIGN_DATABASE`,
`SIGN_ALLOWED_ORIGINS`, and `VITE_ANIMATION_WS_URL` as described in
[backend/README.md](./backend/README.md) and
[ANIMATION_ARCHITECTURE.md](./ANIMATION_ARCHITECTURE.md). There is no
`.env.example`; the gesture service intentionally has no remote endpoint or
configurable public bind address.

## 9. Verification

```powershell
npm.cmd test
npm.cmd run build
.venv/Scripts/python.exe -m pytest backend/tests -q
Push-Location velocity-transcript
.\.venv\Scripts\python.exe -m pytest tests -q
Pop-Location
```

The gesture suite covers the ASL/versioned service contract, loopback and
origin restrictions, body/media limits, low-confidence label suppression, and
preprocessing resource cleanup. A physical-device smoke test is still needed
for camera permission, actual browser MediaRecorder codec support, and
MediaPipe decoding of the browser-produced clip.

## 10. Known limitations and next work

1. Reconcile ASL model provenance and dataset licensing; evaluate the exact
   shipped weights on signer-separated and non-target sign examples.
2. Calibrate or replace the 0.4 softmax threshold and add a real no-sign/
   out-of-vocabulary rejection strategy. A softmax maximum is not an unknown
   detector.
3. Expand vocabulary only with reviewed ASL data and a versioned label manifest.
4. Continuous recognition requires new data/model work for temporal
   segmentation, idle/no-sign detection, debouncing, and phrase-level evaluation.
   The existing fixed-duration classifier must not be re-used as a continuous
   recognizer.
5. Remote/classroom-server inference is out of current scope; it requires a
   separate deployment, consent, retention, access-control, TLS and workload
   design.
6. Improve UI/evaluation with ASL signer review and classroom usability studies;
   current confidence/accuracy does not establish suitability for high-stakes
   communication.
