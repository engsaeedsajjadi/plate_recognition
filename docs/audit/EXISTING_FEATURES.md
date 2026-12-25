# Existing Features — Assessment

Status legend: COMPLETE · PARTIALLY COMPLETE · NOT IMPLEMENTED · BLOCKED · NOT VERIFIED

| # | Feature | Status | Files | Problems | Recommended change | Verification |
|---|---|---|---|---|---|---|
| 1 | Image upload via web form | COMPLETE (demo grade) | `pelak.py: index()`, `templates/index.html` | Extension check only, no MIME sniffing, no auth, synchronous processing in request thread | Move to `POST /api/v1/recognition/image` with magic-byte validation, size limit, auth | Flask test client run on owner's VM (see audit §3) |
| 2 | Plate detection (YOLOv3 Darknet via OpenCV DNN) | PARTIALLY COMPLETE | `pelak.py: detect_plates()`, `yolov3-license-plate.cfg`, `.names` | Weights not distributable, OpenCV 5 incompatible, CPU only, input size hard-coded via env, no model version tracking | Wrap in `DetectorAdapter` (Darknet/OpenCV + ONNX Runtime), config-driven thresholds, record SHA-256 as model version | 4/4 samples detected at 416 on owner's VM |
| 3 | Multiple plates per image | COMPLETE (logic) / NOT VERIFIED (data) | `pelak.py: process_image()` | No sample with >1 plate | Keep; add multi-plate test with synthetic composite | Code review only |
| 4 | Plate crop with padding | COMPLETE | `pelak.py: crop_box()` | Axis-aligned only, no perspective correction | Add perspective/deskew stage | Code review + run |
| 5 | OCR (Hezar CRNN) | NOT VERIFIED / BLOCKED here | `pelak.py: read_plate_text()` | Model download blocked here; image stretched to 256×64 (aspect not preserved); score not used; one plate at a time | `OcrAdapter` with letterbox padding, batch predict, `return_scores=True` for confidence | Hezar source read; needs run on a machine with HF access |
| 6 | Iranian plate parsing | PARTIALLY COMPLETE | `pelak.py: parse_plate()` | Only standard passenger format; letter class too permissive (`[^\d]+?`); no validation score; mixes parsing and display | Dedicated `ai/validation` module with configurable format registry | Ran 6 cases on owner's VM |
| 7 | Persian/Arabic digit normalisation | COMPLETE (basic) | `pelak.py: _DIGIT_MAP` | No normalisation of Arabic letter variants (ي/ی, ك/ک) | Extend in normalisation module | Ran on owner's VM |
| 8 | RTL result page with plate rendering | COMPLETE (demo) | `templates/index.html` | Loads font from CDN (breaks offline/on-prem) | Self-host Vazirmatn in new web app | Rendered via Flask test client |
| 9 | Upload cleanup (1 h) | COMPLETE | `pelak.py: cleanup_old_uploads()` | Runs inside request path | Replace with storage abstraction + retention job | Code review |
| 10 | Concurrency safety | COMPLETE (coarse) | `pelak.py: _inference_lock` | Global lock serialises all inference | Per-worker model instances in Celery/worker processes | Code review |
| 11 | Persistence / history | NOT IMPLEMENTED | – | – | PostgreSQL `recognition_results` etc. | – |
| 12 | Auth, users, tenants | NOT IMPLEMENTED | – | – | Phase 3 | – |
| 13 | Cameras / video / RTSP | NOT IMPLEMENTED | – | – | Phase 5 | – |
| 14 | Access control, parking | NOT IMPLEMENTED | – | – | Phase 6 | – |
| 15 | Deployment (Docker etc.) | NOT IMPLEMENTED | – | – | Phase 1 | – |
| 16 | Tests | NOT IMPLEMENTED | – | – | Phase 1 onward | – |
