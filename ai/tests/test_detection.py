from __future__ import annotations

import os
from pathlib import Path

import cv2
import numpy as np
import pytest

from ai.detection import DarknetOpenCVDetector, DetectorConfig, ModelUnavailableError, validate_box
from ai.detection.base import non_max_suppression
from ai.models import YOLOV3_CFG
from ai.types import BoundingBox

SAMPLES = Path(__file__).resolve().parents[2] / "samples"


def test_config_validation() -> None:
    with pytest.raises(ValueError):
        DetectorConfig(confidence_threshold=1.5)
    with pytest.raises(ValueError):
        DetectorConfig(input_size=400)


@pytest.mark.parametrize(
    ("coords", "expected"),
    [
        ((10, 10, 110, 40), BoundingBox(10, 10, 110, 40)),  # 100x30 plate
        ((-5, -5, 95, 25), BoundingBox(0, 0, 95, 25)),  # clipped to image
        ((10, 10, 14, 14), None),  # too small
        ((10, 10, 30, 110), None),  # tall: not a plate shape
        ((10, 10, 190, 12), None),  # too thin
    ],
)
def test_validate_box(coords: tuple[int, int, int, int], expected: BoundingBox | None) -> None:
    assert validate_box(*coords, width=200, height=120, config=DetectorConfig()) == expected


def test_nms_keeps_best_of_overlapping_boxes_and_sorts() -> None:
    boxes = [BoundingBox(10, 10, 110, 40), BoundingBox(12, 11, 112, 41), BoundingBox(200, 50, 300, 80)]
    result = non_max_suppression(boxes, [0.7, 0.9, 0.8], DetectorConfig())
    assert [d.confidence for d in result] == pytest.approx([0.9, 0.8])
    assert result[0].box == boxes[1]


def test_missing_weights_is_reported(tmp_path: Path) -> None:
    with pytest.raises(ModelUnavailableError, match="not found"):
        DarknetOpenCVDetector(YOLOV3_CFG, tmp_path / "missing.weights")


def test_corrupt_weights_is_reported(tmp_path: Path) -> None:
    bad = tmp_path / "bad.weights"
    bad.write_bytes(b"not darknet")
    with pytest.raises(ModelUnavailableError):
        DarknetOpenCVDetector(YOLOV3_CFG, bad)


# --- ONNX adapter, verified with synthetic graphs that emit fixed predictions -----------------------

requires_onnx = pytest.mark.skipif(
    not all(__import__("importlib.util").util.find_spec(m) for m in ("onnx", "onnxruntime")),
    reason="onnx and onnxruntime are required (pip install '.[dev]')",
)


def _constant_model(path: Path, prediction: np.ndarray, size: int) -> Path:
    import onnx
    from onnx import TensorProto, helper, numpy_helper

    # output = prediction + 0 * mean(input): depends on the input so the runtime keeps the graph honest.
    nodes = [
        helper.make_node("ReduceMean", ["images"], ["mean"], keepdims=0),
        helper.make_node("Constant", [], ["zero"], value=numpy_helper.from_array(np.array(0, np.float32))),
        helper.make_node("Mul", ["mean", "zero"], ["nothing"]),
        helper.make_node(
            "Constant", [], ["pred"], value=numpy_helper.from_array(prediction.astype(np.float32))
        ),
        helper.make_node("Add", ["pred", "nothing"], ["output0"]),
    ]
    graph = helper.make_graph(
        nodes,
        "fake-yolo",
        [helper.make_tensor_value_info("images", TensorProto.FLOAT, [1, 3, size, size])],
        [helper.make_tensor_value_info("output0", TensorProto.FLOAT, list(prediction.shape))],
    )
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)])
    model.ir_version = 8
    onnx.save(model, path)
    return path


@requires_onnx
def test_onnx_yolov8_layout_maps_boxes_back_through_letterbox(tmp_path: Path) -> None:
    from ai.detection.onnx import OnnxYoloDetector

    size = 320
    # Image 640x320 -> letterbox scale 0.5, pad_y = 80. A plate at (100,100)-(300,160) in the original
    # appears at cx=100, cy=145, w=100, h=30 in network input pixels.
    preds = np.zeros((1, 5, 3), np.float32)
    preds[0, :, 0] = [100, 145, 100, 30, 0.92]  # plate
    preds[0, :, 1] = [102, 146, 100, 30, 0.60]  # duplicate -> suppressed by NMS
    preds[0, :, 2] = [250, 200, 60, 20, 0.30]  # below threshold
    model = _constant_model(tmp_path / "v8.onnx", preds, size)

    detector = OnnxYoloDetector(model, DetectorConfig(input_size=size), layout="yolov8")
    detections = detector.detect(np.zeros((320, 640, 3), np.uint8))

    assert len(detections) == 1
    assert detections[0].confidence == pytest.approx(0.92)
    assert detections[0].box == BoundingBox(100, 100, 300, 160)
    assert detector.info.kind == "detector" and len(detector.info.sha256 or "") == 64


@requires_onnx
def test_onnx_yolov5_layout_uses_objectness(tmp_path: Path) -> None:
    from ai.detection.onnx import OnnxYoloDetector

    preds = np.array([[[160, 160, 120, 40, 0.9, 0.9], [160, 160, 120, 40, 0.4, 0.9]]], np.float32)
    model = _constant_model(tmp_path / "v5.onnx", preds, 320)
    detector = OnnxYoloDetector(model, DetectorConfig(input_size=320), layout="yolov5")
    detections = detector.detect(np.zeros((320, 320, 3), np.uint8))
    assert [d.confidence for d in detections] == pytest.approx([0.81])


@requires_onnx
def test_onnx_rejects_unexpected_output_shape(tmp_path: Path) -> None:
    from ai.detection.onnx import OnnxYoloDetector

    model = _constant_model(tmp_path / "bad.onnx", np.zeros((5, 3), np.float32), 320)
    detector = OnnxYoloDetector(model, DetectorConfig(input_size=320))
    with pytest.raises(ValueError, match="unexpected detector output shape"):
        detector.detect(np.zeros((100, 100, 3), np.uint8))


# --- Real YOLOv3 weights (owner-supplied; skipped when absent) -------------------------------------

WEIGHTS = os.environ.get("ANPR_DETECTOR_WEIGHTS")


@pytest.mark.requires_weights
@pytest.mark.skipif(
    not WEIGHTS or not Path(WEIGHTS).is_file(), reason="set ANPR_DETECTOR_WEIGHTS to the .weights file"
)
def test_real_yolov3_detects_a_plate_in_every_sample() -> None:
    detector = DarknetOpenCVDetector(YOLOV3_CFG, Path(WEIGHTS or ""), DetectorConfig(input_size=416))
    samples = sorted(SAMPLES.glob("*.jpg"))
    assert samples
    for sample in samples:
        detections = detector.detect(cv2.imread(str(sample)))
        assert detections, f"no plate detected in {sample.name}"
        assert 0.5 < detections[0].confidence <= 1.0
