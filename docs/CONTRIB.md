# Contributor Guide

## Development setup

The application has separate Python runtimes for its two inference services.
Use Python 3.11 for the teacher speech-to-sign backend and Python 3.12 for the
learner gesture service. From the repository root in PowerShell:

```powershell
uv venv --python 3.11 .venv
uv pip install --python .venv/Scripts/python.exe -r requirements.txt pytest httpx
.venv/Scripts/python.exe -m backend.scripts.prepare_asl --download
uv sync --project velocity-transcript --python 3.12 --group dev
npm.cmd install
```

The first animation-data preparation downloads its source dataset. Gesture
inference uses the checked-in model files and does not require the training
videos.

## Local workflow

Run the complete local stack:

```powershell
npm.cmd run dev
```

This starts/reuses the animation API (`127.0.0.1:8000`), gesture API
(`127.0.0.1:8001`) and Vite (`127.0.0.1:5173`). Keep the terminal open; Ctrl+C
stops services started by the launcher.

## Available scripts

| Command | Purpose |
| --- | --- |
| `npm.cmd run dev` | Start the local animation API, local gesture API and Vite UI |
| `npm.cmd run dev:frontend` | Start only Vite; run both APIs separately |
| `npm.cmd run build` | Create the static production frontend in `dist/` |
| `npm.cmd run preview` | Preview the built frontend; it does not start either API |
| `npm.cmd test` | Run Node.js unit tests in `tests/*.test.js` |
| `.venv\Scripts\python.exe -m pytest backend\tests -q` | Test the Python 3.11 animation backend |
| `velocity-transcript\.venv\Scripts\python.exe -m pytest velocity-transcript\tests -q` | Test the Python 3.12 gesture service |

## Code boundaries

- `src/App.jsx` composes separate teacher and learner modes.
- `backend/app/` owns teacher text-to-ASL animation and legacy matching.
- `velocity-transcript/` owns gesture model preprocessing, classifier inference,
  training assets, and its loopback-only API.
- Keep PyTorch, OpenCV, and MediaPipe out of the animation Python environment.
- Do not route learner camera clips to Render or another remote service.
- Keep the ASL avatar, ISL video catalogue, and learner model vocabulary clearly
  separated.

## Tests and changes

Write focused tests before adding behavior. At minimum, verify the specific
service contract or UI helper being changed, then run the frontend tests and
build. For cross-service changes, also run both Python suites:

```powershell
npm.cmd test
npm.cmd run build
.venv/Scripts/python.exe -m pytest backend/tests -q
Push-Location velocity-transcript
.\.venv\Scripts\python.exe -m pytest tests -q
Pop-Location
```

Do not treat softmax confidence as a calibrated accuracy score or a reliable
unknown-sign detector. The current model is an experimental isolated-sign
classifier; continuous-recognition behavior requires a separately reviewed
dataset, segmentation design, model and evaluation.

## Environment configuration

There is no `.env.example`. The existing animation service reads `SIGN_DATABASE`,
`SIGN_ALLOWED_ORIGINS`, and `VITE_ANIMATION_WS_URL` where documented in
[ARCHITECTURE.md](../ARCHITECTURE.md). The gesture service intentionally has no
configurable public bind address.
