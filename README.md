# VTS-live

ShikshaSign Live is a browser-based classroom accessibility tool for the
GRAVITON 2026 Problem Statement #30. It supports teacher speech-to-sign output
and an experimental learner sign-to-text workflow. The teacher view streams
skeletal coordinates from Python into a WebGL ASL avatar; a separately labeled
legacy mode plays approved Indian Sign Language (ISL) lesson clips.

## Live ASL avatar

The avatar supports **101 distinct daily-use signs**, **117 English aliases**
and **135 Hindi aliases**. Search its vocabulary for greetings, food/drinks,
family, feelings, objects, actions, places, questions and time. Try `I want water`,
`I want a pencil`, `मुझे दूध चाहिए`, or individual words such as `mother` and `coffee`.

The decoupled pipeline is: final transcript → local ASL gloss adapter
→ SQLite landmark library → WebSocket frame chunks → articulated WebGL avatar.
Adaptive filtering, interpolation and short transitions smooth motion; the UI
provides playback speed controls. The avatar has individual finger bones.

This is an **experimental vocabulary composer**, not a trained general ASL
translation model. Unknown words remain captions-only. Sentence grammar and
facial expressions need further model/expert work. No PSL data or provider is used.

## Learner sign-to-text

The classroom includes a separate learner mode. It asks for camera permission
only after **Enable camera**, records one four-second isolated sign after a
countdown, and sends that video to a Python service bound to the same device.
Accepted labels are appended to an editable text area; **Speak text** uses the
browser's speech synthesis only after a user click.

The current model has nine greeting labels and is experimental. It is not a
continuous signing or general ASL sentence translator, and its confidence score
is not calibrated for out-of-vocabulary rejection. The project owner identifies
the current model as ASL, but checked-in training metadata still names the
INCLUDE dataset; reconcile the model's training provenance before making
production accuracy or language claims. See [the integrated system architecture](./ARCHITECTURE.md)
for the model, API, privacy boundary, runtime setup and limitations.

### Start the complete app

For everyday use in this prepared workspace, run **one command**:

```powershell
npm.cmd run dev
```

Open `http://127.0.0.1:5173`. Keep that terminal open. The launcher starts and
checks the Python 3.11 animation service and Python 3.12 gesture service before
starting the page. It automatically restarts either service after an unexpected
exit, up to three restarts in a minute. The page reconnects automatically to
animation; there is no reconnect button. Ctrl+C stops services owned by the
launcher. If a healthy local service already exists, the launcher reuses it;
that service remains managed by its original terminal.

For a new installation, perform this one-time setup first. If you see
`Python environment is missing`, the `.venv` setup has not been completed:

Use Python **3.11** for the speech-to-sign backend and Python **3.12** for
the isolated gesture service. Run from the repository root:

```powershell
uv venv --python 3.11 .venv
uv pip install --python .venv/Scripts/python.exe -r requirements.txt pytest httpx
.venv/Scripts/python.exe -m backend.scripts.prepare_asl --download
uv sync --project velocity-transcript --python 3.12 --group dev
npm.cmd install
```

Preparation downloads about 264 MB once and imports the selected ASL poses.
The environment and data are already prepared in this workspace. Then run:

```powershell
npm.cmd run dev
```

Open `http://127.0.0.1:5173`, enter the classroom and use **Try the live ASL avatar**.
Choose **Learner sign-to-text** to test the isolated-sign model. Gesture mode is
available only while the local Python 3.12 service is running; hosted Render
deployment does not receive learner camera clips.
The text test needs no microphone; live speech uses Chrome/Edge recognition.
Text-to-sign generation uses local Python and local coordinates without a cloud
API. Browser microphone transcription is separate and is not guaranteed offline.
After a connection interruption, wait for **Ready on this laptop** and repeat the
phrase; old speech is deliberately not replayed. Missing dependencies/data or
repeated process failures are reported in the terminal, not hidden by retries.
For frontend-only development with Python managed separately, use
`npm.cmd run dev:frontend`.

## Legacy ISL video library

The original video mode remains local-first:

- React + Vite frontend
- Browser Web Speech API for transcription
- A versioned local sign dictionary for safe phrase matching
- A queued HTML5 video player
- Captions-only fallback for unsupported speech
- Optional FastAPI matching service documented in
  [`ARCHITECTURE.md`](./ARCHITECTURE.md)

### Run the frontend

```bash
npm install
npm run dev:frontend
```

`npm run dev` starts the complete local stack; use `npm run dev:frontend` only
when the Python services are managed separately.

### Backend dependencies

From the repository root:

```bash
python -m pip install -r requirements.txt
```

The root `requirements.txt` belongs to the Python 3.11 animation backend. The
learner gesture service has a separate Python 3.12 environment and dependency
lock in `velocity-transcript/`. See the [contributor guide](./docs/CONTRIB.md)
and [local runbook](./docs/RUNBOOK.md).

Open the printed local URL in Chrome or Edge, allow microphone access, select
English or Hindi, and start the lecture. The browser Speech Recognition API is
not available in every browser.

Place approved `.mp4` files in [`public/signs/`](./public/signs/) using the
paths in [`src/data/signDictionary.json`](./src/data/signDictionary.json).

## Try the supplied video dataset

Open **Enter classroom**, choose **Switch to ISL video library**, choose **English**,
then click **Start lecture** and allow microphone access. Speak any of these
complete titles:

- GOOD MORNING
- SIT DOWN
- Today we will learn about plants
- Leaves take in sunlight and roots take in water
- Plants make food because they have sunlight and water.

The original filenames are preserved under `public/signs/`. Each new dictionary
ID is its filename without `.mp4`; the extra full stop in the last filename is
preserved in its ID but ignored during matching. The existing hello/sign-language
demo clip is also retained. Old plant placeholders without video files have been
replaced with this supplied dataset.

Open **Video library and text test** to click a title or type a transcript and
select **Match and play**. This uses the same matching rules without requiring
microphone access. For example, `Good morning. Sit down. Today we will learn about
plants.` queues three clips in that order.

Matching ignores case, punctuation, and repeated whitespace, but requires a
complete title or explicitly configured alias on whole-word boundaries. It does
not guess semantic matches: `plants`, `sunlight`, or `sit` alone will not play a
longer video. A title split across consecutive final speech results is assembled
for up to 12 seconds between results. Start/stop and language changes reset these
unfinished fragments. The supplied titles are English; Hindi transcription still
works for captions, but no Hindi title aliases have been added.

The ISL video mode has its own playback queue. New matches wait for the current
clip to finish; repeated titles can play again. Videos start muted, preserve their
full aspect ratio, and expose playback controls. A blocked autoplay request shows
a **Play animation** button; a failed media file is reported and skipped. **Stop
lecture** also clears playback. Switching between ASL animation and ISL video
clears both queues to avoid mixing sign languages or replaying stale motion.

### Validate the core

```bash
npm test
npm run build
.venv/Scripts/python.exe -m pytest backend/tests -q
```

Tests cover legacy title matching/playback plus ASL vocabulary, imported
landmarks, streaming order, cancellation, invalid data and motion smoothing.
The gesture service has a separate test suite:

```powershell
Push-Location velocity-transcript
.\.venv\Scripts\python.exe -m pytest tests -q
Pop-Location
```

## Repository map

See [`ARCHITECTURE.md`](./ARCHITECTURE.md) for boundaries, data flow, safety
rules, extension points, service/API contracts and model limitations.

## Deploy to Render

The repository includes [`render.yaml`](./render.yaml) for the existing
teacher-facing app. It installs the Python and JavaScript dependencies,
downloads and prepares the ASL landmark catalogue during the build, builds the
Vite frontend, and serves the frontend plus the API/WebSocket from FastAPI.
The learner gesture service is deliberately not deployed to Render: the
prototype contract requires local loopback inference so camera clips stay on
the learner's device. Use `npm.cmd run dev` on the same device for that mode.

After creating the service from the blueprint:

1. Set `SIGN_ALLOWED_ORIGINS` to the service URL, for example
   `https://shikshasign-live.onrender.com`.
2. Deploy or redeploy after saving the environment variable.
3. Check `https://YOUR-SERVICE.onrender.com/api/health`.
4. Open the service URL in Chrome or Edge and test the text example before
   testing microphone permissions.

The first build downloads the ASLLVD skeleton archive (about 264 MB) and can
take several minutes. Render's free service may sleep when idle; the first
request after sleeping can therefore be slow. The avatar remains experimental,
and public deployment should add authentication, TLS, workload limits, and
dataset licensing review before production use.
