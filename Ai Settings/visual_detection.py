"""Visual-only latest-frame capture, detection, and tracking pipeline."""

from __future__ import annotations

import ctypes
import threading
import time
import importlib
import os
from importlib.metadata import version
from concurrent.futures import Future, ThreadPoolExecutor
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import cv2
import numpy as np
import torch
from ultralytics.cfg import get_cfg
from ultralytics.engine.results import Results
from ultralytics.trackers.byte_tracker import BYTETracker
from ultralytics.utils.checks import check_yaml

try:
    _nms_module = importlib.import_module("ultralytics.utils.nms")
except ModuleNotFoundError:
    _nms_module = importlib.import_module("ultralytics.utils.ops")
non_max_suppression: Any = _nms_module.non_max_suppression


DEFAULT_ENGINE_PATH = (
    Path(__file__).resolve().parents[1]
    / "pt_optimization"
    / "r6_320_7hr"
    / "yolo26n_320"
    / "weights"
    / "best_fp16.trt"
)
ENGINE_PATH = Path(os.getenv("AIMSTAR_ENGINE_PATH", str(DEFAULT_ENGINE_PATH)))
MODEL_INPUT_SIZE = (320, 320)
MODEL_INPUT_SHAPE = (1, 3, 320, 320)
MODEL_OUTPUT_SHAPE = (1, 6, 2100)
CLASS_NAMES = {0: "enemy_body", 1: "enemy_head"}
CONF_THRESHOLD = 0.50
MAX_DETECTION_AGE_MS = 150.0
MAX_LOST_FRAMES = 3
MAX_TRACK_AGE_MS = 250.0
TENSORRT_RTX_BIN = Path(
    os.getenv("AIMSTAR_TENSORRT_RTX_BIN", r"C:\TensorRT-RTX-1.6.1.120\bin")
)
TENSORRT_RTX_VERSION = "1.6.1.120"
PREPROCESS_BACKEND_ENV = "AIMSTAR_PREPROCESS_BACKEND"
PERFORMANCE_LATENCY_SAMPLE_LIMIT = 4096
PERFORMANCE_COUNTERS = ("captured", "inference", "published", "dropped")
PERFORMANCE_LATENCIES = (
    "capture",
    "preprocess",
    "inference",
    "postprocess",
    "total",
)


def _install_dxcam_com_release_workaround() -> None:
    if version("dxcam") != "0.3.0":
        return

    # comtypes finalizes COM pointers with Release(); DXcam 0.3.0 releases these twice.
    from dxcam.core.dxgi_duplicator import DXGIDuplicator
    from dxcam.core.stagesurf import StageSurface

    def release_duplicator(self: Any) -> None:
        if self.duplicator is not None:
            self.release_frame()
            self.duplicator = None

    def release_stage_surface(self: Any) -> None:
        if self.texture is not None:
            self.width = 0
            self.height = 0
            self.texture = None
            self.interface = None

    DXGIDuplicator.release = release_duplicator
    StageSurface.release = release_stage_surface


class _TensorRTRTXBackend:
    def __init__(self, engine_path: Path):
        self.engine_path = Path(engine_path)
        self._dll_directory = None
        self._trt: Any = None
        self._cuda: Any = None
        self._primary_context = None
        self._runtime: Any = None
        self._engine: Any = None
        self._execution_context: Any = None
        self._stream = None
        self.input_shape: tuple[int, ...] | None = None
        self.output_shape: tuple[int, ...] | None = None
        self.device_name: str | None = None
        self.precision: str | None = None
        self._input_device: Any = None
        self._output_device: Any = None
        self.input_buffer: np.ndarray | None = None
        self.output_buffer: np.ndarray | None = None
        self._input_host_pointer = None
        self._output_host_pointer = None

        try:
            self._initialize()
        except Exception:
            self.close()
            raise

    def _initialize(self):
        dll_path = TENSORRT_RTX_BIN / "tensorrt_rtx_1_6.dll"
        if not dll_path.is_file():
            raise RuntimeError(
                f"TensorRT-RTX initialization failed: DLL not found at {dll_path}. "
                "Install TensorRT-RTX 1.6.1.120 or set AIMSTAR_TENSORRT_RTX_BIN."
            )

        runtime_bin = str(TENSORRT_RTX_BIN.resolve())
        path_entries = os.environ.get("PATH", "").split(os.pathsep)
        if runtime_bin.casefold() not in {entry.casefold() for entry in path_entries}:
            os.environ["PATH"] = runtime_bin + os.pathsep + os.environ.get("PATH", "")
        try:
            self._dll_directory = os.add_dll_directory(runtime_bin)
            self._trt = importlib.import_module("tensorrt_rtx")
        except Exception as error:
            raise RuntimeError(
                "TensorRT-RTX initialization failed. Install the SDK's matching "
                f"Python wheel and ensure {dll_path} and its dependencies are available: {error}"
            ) from error

        runtime_version = getattr(self._trt, "__version__", "unknown")
        if runtime_version != TENSORRT_RTX_VERSION:
            raise RuntimeError(
                "TensorRT-RTX initialization failed: expected version "
                f"{TENSORRT_RTX_VERSION}, found {runtime_version}."
            )

        try:
            self._cuda = importlib.import_module("cuda.bindings.driver")
        except Exception as error:
            raise RuntimeError(
                "TensorRT-RTX initialization failed: CUDA driver bindings are missing. "
                "Install the cuda-python dependency from requirements.txt."
            ) from error

        self._cuda_call("cuInit", 0)
        device = self._cuda.CUdevice(0)
        self._primary_context = self._cuda_call("cuDevicePrimaryCtxRetain", device)
        self._cuda_call("cuCtxSetCurrent", self._primary_context)
        try:
            device_name = self._cuda_call("cuDeviceGetName", 256, device)
            if isinstance(device_name, bytes):
                device_name = device_name.decode("utf-8", errors="replace")
            if isinstance(device_name, str) and device_name.strip():
                self.device_name = device_name.strip()
        except RuntimeError as error:
            print(f"[WARN] CUDA device name unavailable: {error}", flush=True)

        try:
            logger = self._trt.Logger(self._trt.Logger.WARNING)
            self._runtime = self._trt.Runtime(logger)
        except Exception as error:
            raise RuntimeError(
                f"TensorRT-RTX initialization failed while creating the runtime: {error}"
            ) from error

        if not self.engine_path.is_file():
            raise RuntimeError(f"TensorRT-RTX engine loading failed: {self.engine_path} not found.")
        try:
            self._engine = self._runtime.deserialize_cuda_engine(
                self.engine_path.read_bytes()
            )
        except Exception as error:
            raise RuntimeError(
                f"TensorRT-RTX engine loading failed for {self.engine_path}: {error}"
            ) from error
        if self._engine is None:
            raise RuntimeError(
                f"TensorRT-RTX engine loading failed: could not deserialize {self.engine_path}."
            )

        self._validate_engine_io()
        self.input_shape = tuple(self._engine.get_tensor_shape("images"))
        self.output_shape = tuple(self._engine.get_tensor_shape("output0"))
        self.precision = (
            "FP16"
            if self._engine.get_tensor_dtype("images") == self._trt.DataType.HALF
            else str(self._engine.get_tensor_dtype("images"))
        )
        try:
            self._execution_context = self._engine.create_execution_context()
        except Exception as error:
            raise RuntimeError(
                f"TensorRT-RTX initialization failed while creating an execution context: {error}"
            ) from error
        if self._execution_context is None:
            raise RuntimeError(
                "TensorRT-RTX initialization failed: could not create an execution context."
            )

        try:
            self._stream = self._cuda_call("cuStreamCreate", 1)
        except Exception as error:
            raise RuntimeError(
                f"TensorRT-RTX CUDA non-blocking stream creation failed: {error}"
            ) from error

        try:
            self._input_device = self._cuda_call(
                "cuMemAlloc", int(np.prod(MODEL_INPUT_SHAPE)) * np.dtype(np.float16).itemsize
            )
            self._output_device = self._cuda_call(
                "cuMemAlloc", int(np.prod(MODEL_OUTPUT_SHAPE)) * np.dtype(np.float16).itemsize
            )
            self.input_buffer, self._input_host_pointer = self._allocate_pinned_array(
                MODEL_INPUT_SHAPE, np.float16
            )
            self.output_buffer, self._output_host_pointer = self._allocate_pinned_array(
                MODEL_OUTPUT_SHAPE, np.float16
            )
        except Exception as error:
            raise RuntimeError(
                f"TensorRT-RTX tensor buffer allocation failed: {error}"
            ) from error

        if not self._execution_context.set_tensor_address("images", int(self._input_device)):
            raise RuntimeError("TensorRT-RTX device tensor allocation failed for input 'images'.")
        if not self._execution_context.set_tensor_address("output0", int(self._output_device)):
            raise RuntimeError("TensorRT-RTX device tensor allocation failed for output 'output0'.")

        self.input_buffer.fill(0)
        self.infer(self.input_buffer)
        print(
            f"Visual detection: loaded TensorRT-RTX {runtime_version} FP16 engine "
            f"from {self.engine_path}",
            flush=True,
        )

    def _validate_engine_io(self):
        expected = {
            "images": (self._trt.TensorIOMode.INPUT, MODEL_INPUT_SHAPE),
            "output0": (self._trt.TensorIOMode.OUTPUT, MODEL_OUTPUT_SHAPE),
        }
        tensor_names = {
            self._engine.get_tensor_name(index)
            for index in range(self._engine.num_io_tensors)
        }
        if tensor_names != set(expected):
            raise RuntimeError(
                "TensorRT-RTX engine loading failed: expected I/O tensors "
                f"{sorted(expected)}, found {sorted(tensor_names)}."
            )

        for name, (expected_mode, expected_shape) in expected.items():
            mode = self._engine.get_tensor_mode(name)
            shape = tuple(self._engine.get_tensor_shape(name))
            dtype = self._engine.get_tensor_dtype(name)
            location = self._engine.get_tensor_location(name)
            if mode != expected_mode or shape != expected_shape:
                raise RuntimeError(
                    f"TensorRT-RTX engine loading failed: {name} has mode {mode} "
                    f"and shape {shape}; expected {expected_mode} and {expected_shape}."
                )
            if dtype != self._trt.DataType.HALF:
                raise RuntimeError(
                    f"TensorRT-RTX engine loading failed: {name} has dtype {dtype}; "
                    "FP16 is required."
                )
            if location != self._trt.TensorLocation.DEVICE:
                raise RuntimeError(
                    f"TensorRT-RTX engine loading failed: {name} is located at {location}; "
                    "device memory is required."
                )

    def _cuda_call(self, operation: str, *args) -> Any:
        try:
            status, *values = getattr(self._cuda, operation)(*args)
        except Exception as error:
            raise RuntimeError(f"CUDA {operation} failed: {error}") from error
        if status != self._cuda.CUresult.CUDA_SUCCESS:
            raise RuntimeError(f"CUDA {operation} failed: {status}")
        return values[0] if len(values) == 1 else tuple(values)

    def _allocate_pinned_array(
        self, shape: tuple[int, ...], dtype: Any
    ) -> tuple[np.ndarray, Any]:
        nbytes = int(np.prod(shape)) * np.dtype(dtype).itemsize
        host_pointer = self._cuda_call("cuMemHostAlloc", nbytes, 0)
        host_buffer = (ctypes.c_ubyte * nbytes).from_address(int(host_pointer))
        array = np.ctypeslib.as_array(host_buffer).view(dtype).reshape(shape)
        return array, host_pointer

    def infer(self, input_fp16: np.ndarray) -> np.ndarray:
        if input_fp16.shape != MODEL_INPUT_SHAPE or input_fp16.dtype != np.float16:
            raise ValueError(
                f"TensorRT-RTX input must be FP16 with shape {MODEL_INPUT_SHAPE}; "
                f"got {input_fp16.dtype} with shape {input_fp16.shape}."
            )
        if self.input_buffer is None or input_fp16.ctypes.data != self.input_buffer.ctypes.data:
            raise ValueError("TensorRT-RTX input must use its pinned host buffer.")
        if self.output_buffer is None:
            raise RuntimeError("TensorRT-RTX output host buffer is unavailable.")

        self._cuda_call(
            "cuMemcpyHtoDAsync",
            self._input_device,
            input_fp16.ctypes.data,
            input_fp16.nbytes,
            self._stream,
        )
        try:
            if not self._execution_context.execute_async_v3(self._stream):
                raise RuntimeError("TensorRT-RTX enqueueV3() returned false.")
        except Exception as error:
            raise RuntimeError(f"TensorRT-RTX enqueueV3() failed: {error}") from error
        self._cuda_call(
            "cuMemcpyDtoHAsync",
            self.output_buffer.ctypes.data,
            self._output_device,
            self.output_buffer.nbytes,
            self._stream,
        )
        self._cuda_call("cuStreamSynchronize", self._stream)
        return self.output_buffer

    def close(self):
        if self._cuda is not None and self._primary_context is not None:
            self._safe_cuda_call("cuCtxSetCurrent", self._primary_context)
            if self._stream is not None:
                self._safe_cuda_call("cuStreamSynchronize", self._stream)
            if self._stream is not None:
                self._safe_cuda_call("cuStreamDestroy", self._stream)
            for allocation in (self._input_device, self._output_device):
                if allocation is not None:
                    self._safe_cuda_call("cuMemFree", allocation)
            for host_pointer in (
                self._input_host_pointer,
                self._output_host_pointer,
            ):
                if host_pointer is not None:
                    self._safe_cuda_call("cuMemFreeHost", host_pointer)

            self.input_buffer = None
            self.output_buffer = None
            self._input_host_pointer = None
            self._output_host_pointer = None
            self._execution_context = None
            self._engine = None
            self._runtime = None
            self._safe_cuda_call("cuDevicePrimaryCtxRelease", self._cuda.CUdevice(0))
            self._primary_context = None

        if self._dll_directory is not None:
            try:
                self._dll_directory.close()
            except Exception:
                pass
            self._dll_directory = None

    def _safe_cuda_call(self, operation: str, *args):
        try:
            self._cuda_call(operation, *args)
        except Exception:
            pass


@dataclass(frozen=True)
class Detection:
    track_id: int
    class_id: int
    confidence: float
    x1: float
    y1: float
    x2: float
    y2: float
    state: str
    capture_timestamp: float
    frame_id: int
    head_track_id: int | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "track_id": self.track_id,
            "class_id": self.class_id,
            "class_name": CLASS_NAMES.get(self.class_id, "unknown"),
            "confidence": self.confidence,
            "x1": self.x1,
            "y1": self.y1,
            "x2": self.x2,
            "y2": self.y2,
            "state": self.state,
            "capture_timestamp": self.capture_timestamp,
            "frame_id": self.frame_id,
            "head_track_id": self.head_track_id,
        }


@dataclass(frozen=True)
class DetectionSnapshot:
    frame_id: int = 0
    capture_timestamp: float = 0.0
    capture_width: int = 1920
    capture_height: int = 1080
    detections: tuple[dict[str, Any], ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "frame_id": self.frame_id,
            "capture_timestamp": self.capture_timestamp,
            "capture_width": self.capture_width,
            "capture_height": self.capture_height,
            "detections": list(self.detections),
        }


@dataclass
class _TrackMemory:
    detection: Detection
    lost_frames: int = 0


@dataclass(frozen=True)
class _PreprocessedFrame:
    frame_id: int
    capture_timestamp: float
    width: int
    height: int
    resized: np.ndarray
    input_fp16: np.ndarray
    slot: int
    preprocess_latency_ms: float


class _PerformanceStatistics:
    def __init__(self):
        self._lock = threading.Lock()
        self._window_started = time.perf_counter()
        self._counts = dict.fromkeys(PERFORMANCE_COUNTERS, 0)
        self._latencies = {
            name: deque(maxlen=PERFORMANCE_LATENCY_SAMPLE_LIMIT)
            for name in PERFORMANCE_LATENCIES
        }
        self._latest_capture_timestamp = None
        self._worker_thread_ids: dict[str, int] = {}
        self._model_metadata = {}

    def record_capture(
        self,
        capture_timestamp: float,
        latency_ms: float,
        source_frame_count: int | None = None,
    ) -> None:
        with self._lock:
            duplicate_timestamp = (
                self._latest_capture_timestamp is not None
                and capture_timestamp <= self._latest_capture_timestamp
            )
            if source_frame_count is None:
                if duplicate_timestamp:
                    return
                source_frame_count = 1
            elif source_frame_count <= 0:
                if duplicate_timestamp:
                    return
                source_frame_count = 1

            self._counts["captured"] += source_frame_count
            self._counts["dropped"] += max(0, source_frame_count - 1)
            if not duplicate_timestamp:
                self._latest_capture_timestamp = capture_timestamp
                self._latencies["capture"].append(max(0.0, latency_ms))

    def record_drop(self) -> None:
        with self._lock:
            self._counts["dropped"] += 1

    def record_inference(self, latency_ms: float) -> None:
        with self._lock:
            self._counts["inference"] += 1
            self._latencies["inference"].append(max(0.0, latency_ms))

    def record_preprocess(self, latency_ms: float) -> None:
        with self._lock:
            self._latencies["preprocess"].append(max(0.0, latency_ms))

    def record_publish(self, total_latency_ms: float, postprocess_latency_ms: float) -> None:
        with self._lock:
            self._counts["published"] += 1
            self._latencies["total"].append(max(0.0, total_latency_ms))
            self._latencies["postprocess"].append(max(0.0, postprocess_latency_ms))

    def set_worker_thread_id(self, name: str) -> None:
        native_id = threading.get_native_id()
        with self._lock:
            self._worker_thread_ids[name] = native_id

    def set_model_metadata(self, metadata: dict[str, str]) -> None:
        with self._lock:
            self._model_metadata = dict(metadata)

    def reset(self) -> None:
        with self._lock:
            self._window_started = time.perf_counter()
            self._counts = dict.fromkeys(PERFORMANCE_COUNTERS, 0)
            for samples in self._latencies.values():
                samples.clear()

    def snapshot(self) -> dict[str, Any]:
        now = time.perf_counter()
        with self._lock:
            elapsed = max(now - self._window_started, 1e-9)
            counts = dict(self._counts)
            samples = {
                name: tuple(values) for name, values in self._latencies.items()
            }
            worker_thread_ids = dict(self._worker_thread_ids)
            model_metadata = dict(self._model_metadata)

        latencies = {}
        for name, values in samples.items():
            if values:
                latencies[name] = {
                    "current": values[-1],
                    "p50": float(np.percentile(values, 50)),
                    "p95": float(np.percentile(values, 95)),
                    "p99": float(np.percentile(values, 99)),
                }
            else:
                latencies[name] = {
                    "current": None,
                    "p50": None,
                    "p95": None,
                    "p99": None,
                }

        return {
            "window_seconds": elapsed,
            "fps": {
                "capture": counts["captured"] / elapsed,
                "inference": counts["inference"] / elapsed,
                "published": counts["published"] / elapsed,
            },
            "dropped_per_second": counts["dropped"] / elapsed,
            "counts": counts,
            "latencies": latencies,
            "worker_thread_ids": worker_thread_ids,
            "model": model_metadata,
        }


class _LatestFrame:
    def __init__(self, performance_statistics: _PerformanceStatistics | None = None):
        self._condition = threading.Condition()
        self._frame: tuple[int, float, np.ndarray] | None = None
        self._closed = False
        self._performance_statistics = performance_statistics

    def publish(
        self,
        frame_id: int,
        capture_timestamp: float,
        frame: np.ndarray,
    ):
        with self._condition:
            if self._closed:
                return
            # A single slot deliberately discards frames the detector did not reach.
            if (
                self._frame is not None
                and self._frame[1] < capture_timestamp
                and self._performance_statistics is not None
            ):
                self._performance_statistics.record_drop()
            self._frame = (frame_id, capture_timestamp, frame)
            self._condition.notify()

    def take(self, timeout: float = 0.1):
        with self._condition:
            self._condition.wait_for(
                lambda: self._frame is not None or self._closed,
                timeout=timeout,
            )
            frame = self._frame
            self._frame = None
            return frame

    def close(self):
        with self._condition:
            self._closed = True
            self._frame = None
            self._condition.notify_all()


class VisualDetectionWorker:
    """Capture and infer on the newest frame, publishing immutable snapshots."""

    def __init__(
        self,
        engine_path: Path = ENGINE_PATH,
        capture_size: tuple[int, int] = (1920, 1080),
        confidence_threshold: float = CONF_THRESHOLD,
        max_lost_frames: int = MAX_LOST_FRAMES,
        max_track_age_ms: float = MAX_TRACK_AGE_MS,
        max_detection_age_ms: float = MAX_DETECTION_AGE_MS,
    ):
        self.engine_path = Path(engine_path)
        self.capture_size = capture_size
        self.confidence_threshold = float(confidence_threshold)
        self.max_lost_frames = int(max_lost_frames)
        self.max_track_age_ms = float(max_track_age_ms)
        self.max_detection_age_ms = float(max_detection_age_ms)
        self._performance_statistics = _PerformanceStatistics()
        self._latest_frame = _LatestFrame(self._performance_statistics)
        self._snapshot_lock = threading.Lock()
        self._snapshot = DetectionSnapshot(
            capture_width=capture_size[0], capture_height=capture_size[1]
        )
        self._stop_event = threading.Event()
        self._capture_thread: threading.Thread | None = None
        self._inference_thread: threading.Thread | None = None
        self._capture = None
        self._capture_returns_owned_frames = False
        self._tracks: dict[int, _TrackMemory] = {}
        self._frame_id = 0

    def start(self):
        if self._capture_thread is not None:
            return
        self._capture = self._create_capture()
        self._capture_thread = threading.Thread(
            target=self._capture_loop, name="visual-capture", daemon=True
        )
        self._inference_thread = threading.Thread(
            target=self._inference_loop, name="visual-inference", daemon=True
        )
        self._capture_thread.start()
        self._inference_thread.start()

    def stop(self):
        self._stop_event.set()
        self._latest_frame.close()
        if self._capture is not None and hasattr(self._capture, "stop"):
            self._capture.stop()
        for thread in (self._capture_thread, self._inference_thread):
            if thread is not None:
                thread.join()
        self._capture_thread = None
        self._inference_thread = None

    def snapshot(self) -> DetectionSnapshot:
        with self._snapshot_lock:
            return self._snapshot

    def performance_snapshot(self) -> dict[str, Any]:
        return self._performance_statistics.snapshot()

    def reset_performance_statistics(self) -> None:
        self._performance_statistics.reset()

    def _create_capture(self):
        try:
            import dxcam

            _install_dxcam_com_release_workaround()
            camera = dxcam.create(output_idx=0, output_color="BGR")
            self._capture_returns_owned_frames = True
        except ImportError:
            try:
                bettercam = importlib.import_module("bettercam")
                camera = bettercam.create(output_idx=0, output_color="BGR")
            except ImportError as error:
                raise RuntimeError(
                    "Install dxcam or bettercam to enable visual detection."
                ) from error
        camera.start(
            region=(0, 0, self.capture_size[0], self.capture_size[1]),
            target_fps=0,
        )
        return camera

    def _capture_loop(self):
        self._performance_statistics.set_worker_thread_id("capture")
        capture = self._capture
        if capture is None:
            return
        last_source_frame_count = None
        while not self._stop_event.is_set():
            captured = (
                capture.get_latest_frame(copy=True, with_timestamp=True)
                if self._capture_returns_owned_frames
                else capture.get_latest_frame(with_timestamp=True)
            )
            if captured is None:
                self._stop_event.wait(0.001)
                continue
            if isinstance(captured, tuple):
                frame, capture_timestamp = captured
            else:
                frame, capture_timestamp = captured, time.perf_counter()
            frame_array = np.asarray(frame)
            if frame_array.ndim != 3:
                continue
            captured_at = time.perf_counter()
            capture_timestamp = float(capture_timestamp)
            source_frame_count = (
                self._capture_frame_count(capture)
                if self._capture_returns_owned_frames
                else None
            )
            if source_frame_count is not None:
                if last_source_frame_count is None or source_frame_count < last_source_frame_count:
                    source_frame_count_delta = source_frame_count
                else:
                    source_frame_count_delta = source_frame_count - last_source_frame_count
                last_source_frame_count = source_frame_count
            else:
                source_frame_count_delta = None
            self._performance_statistics.record_capture(
                capture_timestamp,
                (captured_at - capture_timestamp) * 1000.0,
                source_frame_count_delta,
            )
            self._frame_id += 1
            published_frame = (
                frame_array
                if self._capture_returns_owned_frames
                else frame_array.copy()
            )
            self._latest_frame.publish(
                self._frame_id,
                capture_timestamp,
                published_frame,
            )

    @staticmethod
    def _capture_frame_count(capture) -> int | None:
        runtime = getattr(capture, "_DXCamera__capture_runtime", None)
        if runtime is None:
            return None
        frame_count = getattr(runtime, "frame_count", None)
        return int(frame_count) if frame_count is not None else None

    def _inference_loop(self):
        self._performance_statistics.set_worker_thread_id("inference")
        backend = None
        preprocess_executor = None
        model_input_tensors = []
        prepared_input_tensors = []
        rgb_source_planes = []
        rgb_target_planes = []
        input_fp16 = None
        output_fp16 = None
        try:
            backend = _TensorRTRTXBackend(self.engine_path)
            input_shape = backend.input_shape
            output_shape = backend.output_shape
            if input_shape is None or output_shape is None:
                raise RuntimeError("TensorRT-RTX engine I/O shapes are unavailable.")
            self._performance_statistics.set_model_metadata(
                {
                    "engine": backend.engine_path.name,
                    "backend": "TensorRT",
                    "precision": backend.precision or "N/A",
                    "input_resolution": f"{input_shape[-1]} × {input_shape[-2]}",
                    "output_shape": str(output_shape),
                    "gpu": backend.device_name or "N/A",
                }
            )
            tracker = BYTETracker(
                args=get_cfg(cast(str, check_yaml("bytetrack.yaml")))
            )
            output_float32_buffer = np.empty(MODEL_OUTPUT_SHAPE, dtype=np.float32)
            model_input_buffers = [
                np.empty(
                    (MODEL_INPUT_SIZE[1], MODEL_INPUT_SIZE[0], 3), dtype=np.uint8
                )
                for _ in range(2)
            ]
            prepared_input_buffers = [
                np.empty(MODEL_INPUT_SHAPE, dtype=np.float16) for _ in range(2)
            ]
            preprocess_backend = os.getenv(PREPROCESS_BACKEND_ENV, "torch").strip().lower()
            if preprocess_backend not in {"torch", "numpy"}:
                raise RuntimeError(
                    f"Unsupported preprocessing backend '{preprocess_backend}'. "
                    "Use 'torch' or 'numpy'."
                )
            if backend.input_buffer is None:
                raise RuntimeError("TensorRT-RTX input host buffer is unavailable.")
            input_fp16 = backend.input_buffer
            if preprocess_backend == "torch":
                for slot in range(2):
                    model_input_tensor = torch.from_numpy(model_input_buffers[slot])
                    prepared_input_tensor = torch.from_numpy(
                        prepared_input_buffers[slot]
                    )
                    model_input_tensors.append(model_input_tensor)
                    prepared_input_tensors.append(prepared_input_tensor)
                    rgb_source_planes.append(
                        (
                            model_input_tensor[:, :, 2],
                            model_input_tensor[:, :, 1],
                            model_input_tensor[:, :, 0],
                        )
                    )
                    rgb_target_planes.append(
                        (
                            prepared_input_tensor[0, 0],
                            prepared_input_tensor[0, 1],
                            prepared_input_tensor[0, 2],
                        )
                    )
            normalization_scale = float(np.float16(1.0 / 255.0))
            preprocess_executor = ThreadPoolExecutor(
                max_workers=1, thread_name_prefix="visual-preprocess"
            )
            prepared_future: Future[_PreprocessedFrame | None] = (
                preprocess_executor.submit(
                    self._preprocess_latest_frame,
                    0,
                    model_input_buffers,
                    prepared_input_buffers,
                    model_input_tensors,
                    prepared_input_tensors,
                    rgb_source_planes,
                    rgb_target_planes,
                    preprocess_backend,
                    normalization_scale,
                )
            )
            while not self._stop_event.is_set():
                prepared = prepared_future.result()
                if prepared is None:
                    if self._stop_event.is_set():
                        break
                    prepared_future = preprocess_executor.submit(
                        self._preprocess_latest_frame,
                        0,
                        model_input_buffers,
                        prepared_input_buffers,
                        model_input_tensors,
                        prepared_input_tensors,
                        rgb_source_planes,
                        rgb_target_planes,
                        preprocess_backend,
                        normalization_scale,
                    )
                    continue
                self._performance_statistics.record_preprocess(
                    prepared.preprocess_latency_ms
                )
                frame_id = prepared.frame_id
                capture_timestamp = prepared.capture_timestamp
                width = prepared.width
                height = prepared.height
                resized = prepared.resized
                np.copyto(input_fp16, prepared.input_fp16)
                prepared_future = preprocess_executor.submit(
                    self._preprocess_latest_frame,
                    1 - prepared.slot,
                    model_input_buffers,
                    prepared_input_buffers,
                    model_input_tensors,
                    prepared_input_tensors,
                    rgb_source_planes,
                    rgb_target_planes,
                    preprocess_backend,
                    normalization_scale,
                )
                inference_started = time.perf_counter()
                output_fp16 = backend.infer(input_fp16)
                inference_completed = time.perf_counter()
                inference_latency_ms = (inference_completed - inference_started) * 1000.0
                self._performance_statistics.record_inference(inference_latency_ms)
                postprocess_started = inference_completed
                np.copyto(output_float32_buffer, output_fp16)
                prediction = torch.from_numpy(output_float32_buffer)
                result_boxes = cast(
                    torch.Tensor,
                    non_max_suppression(
                        prediction,
                        conf_thres=self.confidence_threshold,
                        iou_thres=0.7,
                        max_det=300,
                        nc=len(CLASS_NAMES),
                    )[0],
                )
                result = Results(
                    orig_img=resized,
                    path="",
                    names=CLASS_NAMES,
                    boxes=result_boxes,
                )
                if result.boxes is None:
                    raise RuntimeError("Ultralytics NMS returned no detection boxes.")
                detection_device = result.boxes.data.device
                tracks = tracker.update(result.boxes.cpu().numpy(), result.orig_img)
                if len(tracks) > 0:
                    indices = tracks[:, -1].astype(int)
                    result = result[indices]
                    result.update(
                        boxes=torch.as_tensor(tracks[:, :-1], device=detection_device)
                    )
                raw_detections = self._parse_result(
                    result,
                    frame_id,
                    capture_timestamp,
                    width,
                    height,
                )
                detections = self._update_tracks(
                    raw_detections, frame_id, capture_timestamp
                )
                snapshot = self._make_snapshot(
                    frame_id,
                    capture_timestamp,
                    width,
                    height,
                    detections,
                )
                postprocess_completed = time.perf_counter()
                with self._snapshot_lock:
                    self._snapshot = snapshot
                published_at = time.perf_counter()
                self._performance_statistics.record_publish(
                    (published_at - capture_timestamp) * 1000.0,
                    (postprocess_completed - postprocess_started) * 1000.0,
                )
        except Exception as error:
            if not self._stop_event.is_set():
                print(f"[FATAL] TensorRT-RTX visual detection stopped: {error}", flush=True)
            self._stop_event.set()
            self._latest_frame.close()
            if self._capture is not None and hasattr(self._capture, "stop"):
                try:
                    self._capture.stop()
                except Exception:
                    pass
        finally:
            if preprocess_executor is not None:
                preprocess_executor.shutdown(wait=True, cancel_futures=True)
            rgb_source_planes = ()
            rgb_target_planes = ()
            model_input_tensors = []
            prepared_input_tensors = []
            input_fp16 = None
            output_fp16 = None
            if backend is not None:
                backend.close()

    def _preprocess_latest_frame(
        self,
        slot: int,
        model_input_buffers: list[np.ndarray],
        prepared_input_buffers: list[np.ndarray],
        model_input_tensors: list[torch.Tensor],
        prepared_input_tensors: list[torch.Tensor],
        rgb_source_planes: list[tuple[torch.Tensor, ...]],
        rgb_target_planes: list[tuple[torch.Tensor, ...]],
        preprocess_backend: str,
        normalization_scale: float,
    ) -> _PreprocessedFrame | None:
        self._performance_statistics.set_worker_thread_id("preprocess")
        item = self._latest_frame.take()
        if item is None:
            return None
        preprocess_started = time.perf_counter()
        frame_id, capture_timestamp, frame = item
        height, width = frame.shape[:2]
        if (width, height) != self.capture_size:
            frame = cv2.resize(frame, self.capture_size, interpolation=cv2.INTER_LINEAR)
            height, width = self.capture_size[1], self.capture_size[0]
        resized = cv2.resize(
            frame,
            MODEL_INPUT_SIZE,
            dst=model_input_buffers[slot],
            interpolation=cv2.INTER_LINEAR,
        )
        if preprocess_backend == "torch":
            for source_plane, target_plane in zip(
                rgb_source_planes[slot], rgb_target_planes[slot]
            ):
                target_plane.copy_(source_plane)
            prepared_input_tensors[slot].mul_(normalization_scale)
        else:
            input_rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
            np.copyto(
                prepared_input_buffers[slot][0],
                input_rgb.transpose(2, 0, 1),
                casting="unsafe",
            )
            prepared_input_buffers[slot] *= np.float16(1.0 / 255.0)
        return _PreprocessedFrame(
            frame_id,
            capture_timestamp,
            width,
            height,
            resized,
            prepared_input_buffers[slot],
            slot,
            (time.perf_counter() - preprocess_started) * 1000.0,
        )

    def _parse_result(self, result, frame_id, capture_timestamp, width, height):
        if result is None or result.boxes is None or len(result.boxes) == 0:
            return []
        boxes = result.boxes
        coordinates = boxes.xyxy.detach().cpu().numpy()
        classes = boxes.cls.detach().cpu().numpy().astype(int)
        confidences = boxes.conf.detach().cpu().numpy()
        ids = (
            boxes.id.detach().cpu().numpy().astype(int)
            if boxes.id is not None
            else np.arange(len(coordinates), dtype=int)
        )
        source_width, source_height = MODEL_INPUT_SIZE
        scale_x = width / source_width
        scale_y = height / source_height
        detections = []
        for box, class_id, confidence, track_id in zip(
            coordinates, classes, confidences, ids
        ):
            if class_id not in CLASS_NAMES:
                continue
            x1, y1, x2, y2 = box
            detections.append(
                Detection(
                    int(track_id),
                    int(class_id),
                    float(confidence),
                    float(x1 * scale_x),
                    float(y1 * scale_y),
                    float(x2 * scale_x),
                    float(y2 * scale_y),
                    "DETECTED",
                    capture_timestamp,
                    frame_id,
                )
            )
        return detections

    def _update_tracks(self, raw_detections, frame_id, capture_timestamp):
        bodies = [item for item in raw_detections if item.class_id == 0]
        heads = [item for item in raw_detections if item.class_id == 1]
        paired_head_ids: set[int] = set()
        detections: list[Detection] = []
        for body in bodies:
            matching_head = next(
                (
                    head
                    for head in heads
                    if head.track_id not in paired_head_ids
                    and self._contains(body, head)
                ),
                None,
            )
            if matching_head is not None:
                paired_head_ids.add(matching_head.track_id)
            detections.append(
                Detection(
                    body.track_id,
                    body.class_id,
                    body.confidence,
                    body.x1,
                    body.y1,
                    body.x2,
                    body.y2,
                    body.state,
                    body.capture_timestamp,
                    body.frame_id,
                    matching_head.track_id if matching_head else None,
                )
            )
        detections.extend(
            head for head in heads if head.track_id not in paired_head_ids
        )
        current_ids = {item.track_id for item in detections}
        for detection in detections:
            self._tracks[detection.track_id] = _TrackMemory(detection)
        for track_id, memory in list(self._tracks.items()):
            if track_id in current_ids:
                continue
            memory.lost_frames += 1
            age_ms = (time.perf_counter() - memory.detection.capture_timestamp) * 1000
            if memory.lost_frames > self.max_lost_frames or age_ms > self.max_track_age_ms:
                del self._tracks[track_id]
            else:
                memory.detection = Detection(
                    memory.detection.track_id,
                    memory.detection.class_id,
                    memory.detection.confidence,
                    memory.detection.x1,
                    memory.detection.y1,
                    memory.detection.x2,
                    memory.detection.y2,
                    "TRACKING",
                    memory.detection.capture_timestamp,
                    memory.detection.frame_id,
                    memory.detection.head_track_id,
                )
        return tuple(
            memory.detection.as_dict()
            for memory in self._tracks.values()
            if (time.perf_counter() - memory.detection.capture_timestamp) * 1000
            <= self.max_detection_age_ms
        )

    @staticmethod
    def _contains(body: Detection, head: Detection):
        center_x = (head.x1 + head.x2) / 2
        center_y = (head.y1 + head.y2) / 2
        return (
            body.x1 <= center_x <= body.x2
            and body.y1 <= center_y <= body.y2
            and head.x2 >= body.x1
            and head.x1 <= body.x2
        )

    def _make_snapshot(
        self,
        frame_id,
        capture_timestamp,
        width,
        height,
        detections,
    ):
        return DetectionSnapshot(
            frame_id=frame_id,
            capture_timestamp=capture_timestamp,
            capture_width=width,
            capture_height=height,
            detections=detections,
        )
