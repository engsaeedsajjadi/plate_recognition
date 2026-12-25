# Repository Audit — Phase 0

Audit date: 2026-12-04
Audited revision: `f4af7b2` on `main` (the only commit at the time of the audit)
Branches at audit time: `main` only.

All results below were obtained by actually running code. Where something could not
be run, it is marked **NOT VERIFIED** or **BLOCKED** with the reason.

## 1. Inventory

| Path | Size | Purpose |
|---|---|---|
| `pelak.py` | 259 lines | Flask app: upload form, YOLOv3 plate detection (OpenCV DNN), Hezar CRNN OCR, Iranian plate parsing |
| `templates/index.html` | 85 lines | Persian RTL upload page, renders results as an Iranian plate |
| `yolov3-license-plate.cfg` | 788 lines | Darknet YOLOv3 config, 1 class, 3 YOLO heads (`filters=18`), trained at 608×608 |
| `license_plate.names` | 1 line | Class list: `license_plate` |
| `yolov3-license-plate.weights` | 246,305,388 bytes | **Not in Git** (`.gitignore: *.weights`). Present only on the owner's machine (`D:\project\plate_recognition`) |
| `samples/plate_sample_{1..4}.jpg` | 8–46 KB | Sample images of Iranian plates (provenance/licence unknown) |
| `static/uploads/.gitkeep` | – | Upload directory placeholder |
| `requirements.txt` | 4 deps | `flask`, `opencv-python>=4.8,<5`, `numpy`, `hezar` (unpinned) |
| `README.md` | – | Persian install/run guide |

There is no database, no tests, no Docker/deployment configuration, no CI, no licence file.

### Model fingerprints (computed on the owner's machine)

| File | SHA-256 |
|---|---|
| `yolov3-license-plate.weights` | `d8ce7cd7cbb512b394b64201a2c113c17861f5fdb5f1fb70afe4350a5c140168` |
| `yolov3-license-plate.cfg` | `1a3de2255a0164dea18e68b40565c05d9db3ea4cd37119491f2501aa0377eb72` |
| `license_plate.names` | `5219a8ddd06984a6dab9f59742fd8247e5c24a2c75114dcc60a0539affea1510` |

Darknet weights header: format version 0.2.5, `seen = 166,400` images (≈2,600 iterations at
batch 64, far below the cfg's `max_batches = 500200`). Training provenance, dataset and licence
of the weights are unknown.

## 2. History

Before commit `f4af7b2`, the project existed only on the owner's disk. A first review on the same
day found and fixed: per-request model reloading, a crash when OCR returned an unexpected shape
(`None.strip()`), character-reversal of plate text, `debug=True`, fixed upload file names (race +
cache), cwd-relative paths, missing upload validation. Those fixes are what `f4af7b2` contains.

## 3. What was run and what happened

| Check | Environment | Result |
|---|---|---|
| Import `pelak.py` without weights | Cloud, Python 3.12, OpenCV 4.14 | **Fails at import**: `cv2.error … Failed to parse NetParameter file … .weights`. The app cannot start without the weights file. |
| Import with OpenCV 5.1 | Owner's VM, Python 3.10 | **Fails**: OpenCV 5 removed `cv2.dnn.readNetFromDarknet`. Now guarded with a clear error; `requirements.txt` pins `<5`. |
| YOLOv3 detection on 4 samples | Owner's VM, OpenCV 4.14, CPU, 2 vCPU | All 4 detected at 416×416 (max class score 0.77 / 0.99 / 0.79 / 0.92). At 608×608 sample 4 is **missed** (score 0.00). |
| Detection latency (single image, CPU) | same | 416: 440–760 ms after warm-up (first call 3.4 s). 608: 980–1,070 ms. Not a benchmark: 2 vCPU VM, 4 images. |
| Flask routes end-to-end (OCR stubbed) | same | GET 200; POST with valid images 200; non-image extension rejected; fake `.jpg` rejected; 11 MB upload → 413; empty form → error message. |
| Hezar CRNN OCR | Cloud and owner's VM | **BLOCKED**: `huggingface.co` is not reachable from either environment (proxy 403), so the model `hezarai/crnn-fa-64x256-license-plate-recognition` cannot be downloaded. OCR has not been executed in this audit. |
| Docker image builds | Cloud | **BLOCKED**: Docker Hub (`registry-1.docker.io`) is not reachable (proxy 403). `docker compose config` validation is possible; image builds are not. |
| Existing tests | – | None exist. |

## 4. Hezar OCR API (verified by reading hezar 1.0.0 source, not by execution)

- `Model.load(hub_id)` downloads config + weights from Hugging Face Hub.
- `model.predict(images, return_scores=True)` accepts a list of numpy HWC uint8 RGB arrays,
  internally resizes to the configured size (256×64, **without** preserving aspect ratio),
  normalises, runs CRNN + CTC greedy decode.
- Returns `list[Image2TextOutput(text, score)]`; `score` = mean over time steps of the max softmax
  probability — usable as plate-level OCR confidence. No per-character confidence is exposed.
- `reverse_output_digits` in the model config is applied inside `post_process`, which explains
  why the original code needed hacks to get the order right.
- Hard dependency on `torch>=2.1`, `transformers`, `tokenizers`, `omegaconf`, `huggingface-hub`.

## 5. Conclusions

1. The detection half of the pipeline works with the owner's local weights; it is unusable
   anywhere the weights are absent and the weights cannot be redistributed until their licence
   is known.
2. The OCR half has never been verified in this audit. Its API is understood from source.
3. The application is a single-process demo: no persistence, no auth, no multi-tenancy, no camera
   input, no deployment story. Everything in the target product beyond "upload image → read
   plate" is new work.
4. Nothing in the current code needs to be discarded: the detector configuration, the Iranian
   plate parser and the RTL template are reusable and will be migrated into the new structure.

See `EXISTING_FEATURES.md`, `TECHNICAL_RISKS.md`, `MIGRATION_PLAN.md`.
