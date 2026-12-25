# AI Recognition Pipeline

Package: `ai/` (no dependency on the API or database). Entry point: `ai.pipelines.RecognitionPipeline`.

## Stages

| # | Stage | Module | Notes |
|---|---|---|---|
| 1 | Input validation | `ai.preprocessing.decode_image` | Magic bytes (JPEG/PNG/WebP/BMP), byte limit, pixel limit; file name and Content-Type are not trusted |
| 2 | Decoding | same | OpenCV, BGR |
| 3 | Quality assessment | `assess_quality` | brightness, contrast, Laplacian sharpness, size → warning flags only (never block) |
| 4 | Vehicle detection | – | **Not implemented** (optional in spec; plates are detected directly) |
| 5 | Plate detection | `ai.detection.*` | Adapter interface `PlateDetector`; config: confidence, IoU, input size, box shape limits |
| 6 | Localisation | `validate_box`, NMS | clip, min size, aspect 0.7–10, NMS, max detections |
| 7 | Rotation correction | `deskew` | in-plane rotation up to ±20°; full perspective (keystone) correction **not implemented** |
| 8 | Enhancement | `enhance_contrast` | CLAHE, off by default (`PipelineConfig.enhance_contrast`) |
| 9 | OCR | `ai.ocr.*` | Adapter interface `PlateOcr`; batched; aspect-preserving letterbox to 256×64 by default |
| 10 | Normalisation | `ai.validation.normalize_plate_text` | Persian/Arabic digits → ASCII, Arabic letter variants → Persian, separators/bidi marks removed, lone alef → `الف` |
| 11 | Iranian format validation | `ai.validation.PlateValidator` | configurable registry; never rewrites text |
| 12 | Confidence | `ConfidencePolicy` | combined = detection × OCR × validation score |
| 13 | Duplicate suppression | NMS within an image | temporal suppression across frames belongs to live ANPR (Phase 5) |
| 14 | Persistence | API `recognition` module | images in object storage, metadata in PostgreSQL |
| 15 | Event publishing | – | Phase 5 (traffic events, WebSocket) |

## Adapters

| Adapter | Framework | Status |
|---|---|---|
| `DarknetOpenCVDetector` | OpenCV DNN (Darknet cfg + weights) | **Verified** with the owner's YOLOv3 weights on 4 sample images (all detected; scores 0.767 / 0.991 / 0.792 / 0.918, identical to the original `pelak.py`). CPU; CUDA backend selectable but not tested. Requires OpenCV < 5. |
| `OnnxYoloDetector` | ONNX Runtime, `yolov8` or `yolov5` output layouts | Decoding, letterbox inverse mapping, NMS and runtime path **verified with synthetic ONNX graphs**. No real ONNX plate model exists in the project yet. |
| `HezarCrnnOcr` | hezar 1.x / PyTorch | Adapter contract **verified with a stand-in module** reproducing hezar 1.0's API. The real model has **not been executed** (Hugging Face unreachable from the build environment). |

Models load **once per worker process** (`app.modules.recognition.engine.get_pipeline`); a load failure
is cached for 60 s and reported as `engine_unavailable` instead of crashing the worker.
`cv2.dnn` and the Hezar model are guarded by locks; `onnxruntime.InferenceSession.run` is thread-safe.

### OCR resize mode

Hezar resizes every input to 256×64 without preserving aspect ratio. The pipeline letterboxes the crop
to 256×64 first (`ANPR_OCR_RESIZE_MODE=letterbox`), so characters are not stretched. **Whether this
improves accuracy for this model has not been measured** — the model may have been trained on stretched
crops. `stretch` reproduces the original behaviour. Decide with a labelled evaluation set.

## Iranian plate formats (registry)

| Name | Pattern (canonical text) | Example | Parts |
|---|---|---|---|
| `standard` | 2 digits · letter · 3 digits · 2-digit region | `12ب34567` → `۱۲ ب ۳۴۵ - ۶۷` | two, letter, three, region |
| `motorcycle` | 3-digit region · 5-digit serial | `12345678` | region, serial |

Letter categories (taxi `ت`, public transport `ع`, government `الف`, police `پ`, disabled `ژ`, diplomatic
`D`/`S`, …) follow common conventions and are informational; verify them against current regulations
before using them in any decision. Unknown formats are returned as `unknown` (score 0) for review, never
"corrected". A known layout with an unregistered letter is `unknown_letter` (score 0.5).
Formats are `PlateFormat(name, regex, letters)` objects; new formats are added without code changes
to the pipeline.

## Confidence policy

| Signal | Source |
|---|---|
| `detection_confidence` | detector class score (YOLOv3: class probability × objectness) |
| `ocr_confidence` | Hezar: mean of per-timestep max softmax; `null` if a provider reports none (counted as 0.5) |
| `validation_score` | 1 / 0.5 / 0 as above |
| `confidence` | product of the three |

| Decision | Rule (defaults, configurable) |
|---|---|
| `auto_accept` | confidence ≥ 0.85 **and** format valid — *eligible* for automatic processing only |
| `review` | confidence ≥ 0.50, or text matches a known layout |
| `reject` | otherwise, or empty OCR text |

The thresholds are placeholders until calibrated on labelled data. A recognition result never establishes
vehicle identity and never by itself opens a barrier (Phase 6 access engine decides).

## Supplying models

| Model | How |
|---|---|
| YOLOv3 weights | Place `yolov3-license-plate.weights` in `ai/models/yolov3-license-plate/`, or set `ANPR_DETECTOR_WEIGHTS`. Docker: `ANPR_MODELS_DIR` is mounted read-only at `/models`. Its SHA-256 becomes the recorded model version. |
| ONNX detector | `ANPR_DETECTOR_BACKEND=onnx`, `ANPR_DETECTOR_WEIGHTS=/path/model.onnx`, `ANPR_DETECTOR_ONNX_LAYOUT=yolov8\|yolov5` |
| Hezar OCR | Downloaded from Hugging Face on first load. Offline: pre-populate a cache directory on a connected machine and set `ANPR_OCR_CACHE_DIR` (Docker volume `hezar-cache`). |

## Measured performance

Only one measurement exists and it is **not a benchmark**: YOLOv3 at 416×416 on the owner's 2-vCPU VM,
OpenCV 4.14, CPU — 0.5–0.6 s per image after warm-up (first call 2.6 s). OCR latency is unknown.
No accuracy figures exist; none will be published without a labelled, independent dataset.
