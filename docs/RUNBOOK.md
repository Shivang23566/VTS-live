# Local Runbook

## Start the application

After completing setup in [CONTRIB.md](./CONTRIB.md), run:

```powershell
npm.cmd run dev
```

Wait for both local Python readiness messages, then open
`http://127.0.0.1:5173`. The launcher starts the animation API at port 8000, the
loopback-only gesture API at port 8001, and Vite at port 5173. Ctrl+C shuts down
processes created by this launcher.

## Health checks

| Service | Check |
| --- | --- |
| Teacher animation | `http://127.0.0.1:8000/api/health` |
| Animation catalogue | `http://127.0.0.1:8000/api/catalog` |
| Learner gesture model | `http://127.0.0.1:8001/api/gesture/v1/health` |
| Classroom UI | `http://127.0.0.1:5173` |

Health endpoints confirm process/model readiness only. They do not prove
recognition accuracy or the model's training-data provenance.

## Monitoring and alerts

There is no external monitoring or alerting configured for this prototype. In
local development, watch the launcher terminal for readiness, restart-limit,
model-loading and inference errors. Check the service health endpoints above
when the UI reports that a local model or animation service is unavailable.
Before hosting learner inference remotely, add service-level availability,
latency and resource alerts without logging raw camera clips or transcripts.

## Common failures

### Gesture model service does not start

Confirm Python 3.12 and the nested environment exist:

```powershell
uv sync --project velocity-transcript --python 3.12 --group dev
```

Confirm `velocity-transcript\models\combined_lstm.pt` and
`velocity-transcript\models\label_map.json` exist, then retry `npm.cmd run dev`.
Model loading or label-map mismatch is a startup error, not a captions-only
success response.

### Port 8001 is occupied

The launcher reuses port 8001 only if the existing process returns a valid
gesture health response. Otherwise, stop the specific process holding the port
or use the running, verified service. Do not bind the gesture service to a
public interface.

### Browser cannot access the camera

Use the local Vite URL, select **Enable camera**, and allow camera permission in
the browser. The browser must support `getUserMedia` and `MediaRecorder`.
Camera tracks stop when the camera is turned off or learner mode is left. If
permission was denied, update the browser site permission and try again.

### Capture is rejected or has no result

Keep hands in frame during the countdown and full four-second capture. The
service rejects unsupported WebM/MP4 types, clips larger than 16 MiB, clips
shorter than 12 decoded frames, and clips where no hand landmarks were found.
Low-confidence results intentionally add no label; repeat the sign or correct
the editable text manually.

The current classifier only returns one of nine configured labels. It may
confidently misclassify signs outside its vocabulary; the 0.4 score threshold
is not a calibrated out-of-vocabulary detector.

### Vite starts but a Python service is unavailable

`npm.cmd run dev:frontend` starts Vite only. Use `npm.cmd run dev` for the
complete stack, or start each Python service separately using the commands in
[ARCHITECTURE.md](../ARCHITECTURE.md). Inspect the launcher terminal for Python
startup and model-loading errors.

## Deployment boundary

The Render blueprint serves the teacher-facing Vite application and animation
API. It intentionally does not deploy the gesture service; the current learner
flow requires inference on the same device as the browser. Do not change
deployment routing to send classroom camera clips to a hosted API without
reviewing consent, retention, access control, TLS, workload limits and model
provenance.

## Recovery and rollback

For local development, stop the launcher with Ctrl+C and restart after fixing
the reported service error. For a production release, revert or redeploy the
last known-good application revision through the hosting provider; do not
delete local model/data directories as a recovery shortcut. Keep model weights,
label maps and preprocessing versions aligned when rolling back.
