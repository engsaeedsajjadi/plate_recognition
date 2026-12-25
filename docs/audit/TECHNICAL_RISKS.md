# Technical Risks

| # | Risk | Severity | Evidence | Mitigation |
|---|---|---|---|---|
| R1 | Detector weights are not in the repository and have unknown licence/provenance | High | 246 MB file only on owner's disk; `.gitignore` excludes it | Load from configurable path; record SHA-256 in `model_versions`; never commit; document how to supply it. Owner must confirm licence before any commercial distribution. |
| R2 | Detector is under-trained | High | Darknet header `seen=166,400` vs `max_batches=500,200`; sample 4 missed at 608 | Do not publish accuracy numbers. Plan a labelled evaluation set and retraining/replacement (modern YOLO → ONNX). |
| R3 | OCR has not been executed in this audit | High | Hugging Face blocked in both environments | Adapter isolates the dependency; tests use a fake OCR provider; real-model test is marked and runs only where the model is available. |
| R4 | OpenCV 5 dropped Darknet support | Medium | Verified failure with OpenCV 5.1 | Pin `<5` for the Darknet adapter; add ONNX Runtime adapter as the long-term path. |
| R5 | Heavy OCR dependency stack (torch, transformers) | Medium | Hezar `Requires-Dist` | Ship OCR as an optional extra and in AI worker images only; API image stays slim. |
| R6 | CPU latency ~0.5–1 s per image for YOLOv3 at 416 on 2 vCPU | Medium | Measured on owner's VM | Move inference into workers; bounded queues; frame skipping for video; benchmark on target hardware before promising camera counts. |
| R7 | Sample images have unknown licence and show real plates | Medium | `samples/` | Keep for local testing; review before public distribution; synthetic test images for CI. |
| R8 | Docker images cannot be built in the development environment | Medium | Docker Hub blocked | Validate compose files syntactically; CI on GitHub Actions builds images. |
| R9 | Plate data is personal data in many jurisdictions | High | Product scope | Retention policies, access control, audit logs, protected media endpoints (Phase 3/8). |
| R10 | Recognition confidence used for physical access | High | Product scope | Access engine with explicit policy; confidence is one input, never sole criterion (Phase 6). |
| R11 | Scope vs. single developer | High | 24 frontend pages, 20+ modules | Strict phase order; IMPLEMENTATION_STATUS.md kept honest. |
