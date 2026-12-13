from pathlib import Path
import time
import importlib
import json
import ctypes
from typing import Any, Callable, cast

import numpy as np


# TensorRT and CUDA are native packages without complete Pylance stubs.
trt: Any = importlib.import_module("tensorrt")
cu: Any = importlib.import_module("cuda.bindings.driver")

ENGINE_PATH = Path(r"C:\aimstar\Ai Settings\Ai Model\best.engine")

TRT_LOGGER = trt.Logger(trt.Logger.WARNING)


def _allocate_pinned_array(shape: tuple[int, ...], dtype: Any):
    np_dtype = np.dtype(dtype)
    nbytes = int(np.prod(shape)) * np_dtype.itemsize
    _, host_pointer = cu.cuMemHostAlloc(nbytes, 0)
    host_buffer = (ctypes.c_ubyte * nbytes).from_address(int(host_pointer))
    array = np.ctypeslib.as_array(host_buffer).view(np_dtype).reshape(shape)
    return array, host_pointer


def _measure_phase(
    iterations: int, stream: Any, operation: Callable[[], None]
) -> tuple[float, float, float]:
    _, start_event = cu.cuEventCreate(0)
    _, end_event = cu.cuEventCreate(0)
    cu.cuStreamSynchronize(stream)
    cu.cuEventRecord(start_event, stream)
    host_enqueue_seconds = 0.0
    host_started = time.perf_counter()

    for _ in range(iterations):
        enqueue_started = time.perf_counter()
        operation()
        host_enqueue_seconds += time.perf_counter() - enqueue_started

    cu.cuEventRecord(end_event, stream)
    cu.cuEventSynchronize(end_event)
    host_latency_seconds = time.perf_counter() - host_started
    _, gpu_elapsed_ms = cu.cuEventElapsedTime(start_event, end_event)
    cu.cuEventDestroy(start_event)
    cu.cuEventDestroy(end_event)
    return (
        host_enqueue_seconds * 1000 / iterations,
        gpu_elapsed_ms / iterations,
        host_latency_seconds * 1000 / iterations,
    )


def _read_engine_payload(engine_path: Path) -> bytes:
    data = engine_path.read_bytes()
    if len(data) < 4:
        return data

    metadata_size = int.from_bytes(data[:4], byteorder="little")
    metadata_end = 4 + metadata_size
    if metadata_end >= len(data) or data[4:5] != b"{":
        return data

    try:
        json.loads(data[4:metadata_end].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return data
    return data[metadata_end:]


def main():
    print(f"TensorRT: {trt.__version__}")
    print(f"Engine:   {ENGINE_PATH}")

    if not ENGINE_PATH.exists():
        raise FileNotFoundError(f"Engine not found: {ENGINE_PATH}")

    cu.cuInit(0)

    device = cu.CUdevice(0)
    _, context = cu.cuDevicePrimaryCtxRetain(device)
    cu.cuCtxSetCurrent(context)

    runtime = trt.Runtime(TRT_LOGGER)
    engine = runtime.deserialize_cuda_engine(_read_engine_payload(ENGINE_PATH))

    if engine is None:
        raise RuntimeError(
            "Failed to load TensorRT engine. The existing best.engine is not "
            "compatible with TensorRT 11.3 (its header is not a TensorRT engine). "
            "Rebuild it from Ai Settings/Ai Model/best.onnx with the installed "
            "TensorRT version before running this benchmark."
        )

    execution_context = engine.create_execution_context()

    print("\nEngine information:")
    for i in range(engine.num_io_tensors):
        name = engine.get_tensor_name(i)
        mode = engine.get_tensor_mode(name)
        shape = engine.get_tensor_shape(name)
        dtype = engine.get_tensor_dtype(name)

        print(
            f"  {name}: "
            f"{'INPUT' if mode == trt.TensorIOMode.INPUT else 'OUTPUT'} "
            f"shape={shape} dtype={dtype}"
        )

    # Find the input tensor.
    input_name = None
    input_shape: tuple[int, ...] | None = None

    for i in range(engine.num_io_tensors):
        name = engine.get_tensor_name(i)

        if engine.get_tensor_mode(name) == trt.TensorIOMode.INPUT:
            input_name = name
            input_shape = tuple(engine.get_tensor_shape(name))
            break

    if input_name is None:
        raise RuntimeError("No input tensor found.")

    input_shape = cast(tuple[int, ...], input_shape)

    if any(x < 0 for x in input_shape):
        raise RuntimeError(
            f"Dynamic input shape detected: {input_shape}. "
            "This benchmark expects a static engine."
        )

    input_dtype = trt.nptype(engine.get_tensor_dtype(input_name))

    input_data, input_host = _allocate_pinned_array(input_shape, input_dtype)
    input_data[:] = np.random.random(input_shape).astype(input_dtype)

    # Allocate device memory.
    input_nbytes = input_data.nbytes
    _, input_device = cu.cuMemAlloc(input_nbytes)

    # Allocate outputs.
    output_buffers = {}
    output_host = {}
    output_host_allocations = []

    for i in range(engine.num_io_tensors):
        name = engine.get_tensor_name(i)

        if engine.get_tensor_mode(name) != trt.TensorIOMode.OUTPUT:
            continue

        shape = tuple(engine.get_tensor_shape(name))
        dtype = trt.nptype(engine.get_tensor_dtype(name))

        host, host_pointer = _allocate_pinned_array(shape, dtype)
        _, device_mem = cu.cuMemAlloc(host.nbytes)

        output_host[name] = host
        output_host_allocations.append(host_pointer)
        output_buffers[name] = device_mem

    _, stream = cu.cuStreamCreate(0)

    execution_context.set_tensor_address(
        input_name, int(input_device)
    )

    for name, device_mem in output_buffers.items():
        execution_context.set_tensor_address(
            name, int(device_mem)
        )

    print("\nWarming up...")

    for _ in range(100):
        cu.cuMemcpyHtoDAsync(
            input_device,
            input_data.ctypes.data,
            input_nbytes,
            stream,
        )

        if not execution_context.execute_async_v3(stream):
            raise RuntimeError("TensorRT execution failed.")

    cu.cuStreamSynchronize(stream)

    iterations = 1000

    def copy_input():
        cu.cuMemcpyHtoDAsync(
            input_device,
            input_data.ctypes.data,
            input_nbytes,
            stream,
        )

    def execute():
        if not execution_context.execute_async_v3(stream):
            raise RuntimeError("TensorRT execution failed.")

    def copy_outputs():
        for name, device_mem in output_buffers.items():
            cu.cuMemcpyDtoHAsync(
                output_host[name].ctypes.data,
                device_mem,
                output_host[name].nbytes,
                stream,
            )

    print(f"Measuring {iterations} iterations per phase...")
    h_to_d_enqueue_ms, h_to_d_gpu_ms, _ = _measure_phase(
        iterations, stream, copy_input
    )
    execute_enqueue_ms, execution_gpu_ms, _ = _measure_phase(
        iterations, stream, execute
    )
    d_to_h_enqueue_ms, d_to_h_gpu_ms, _ = _measure_phase(
        iterations, stream, copy_outputs
    )

    def full_pipeline_iteration():
        copy_input()
        execute()
        copy_outputs()

    _, _, total_host_latency_ms = _measure_phase(
        iterations, stream, full_pipeline_iteration
    )

    fps = 1000.0 / total_host_latency_ms

    print("\n==============================")
    print(f"CPU enqueue (H->D):     {h_to_d_enqueue_ms:.3f} ms")
    print(f"CPU enqueue (TensorRT): {execute_enqueue_ms:.3f} ms")
    print(f"CPU enqueue (D->H):     {d_to_h_enqueue_ms:.3f} ms")
    print(f"GPU execution:          {execution_gpu_ms:.3f} ms")
    print(f"H->D copy (GPU):        {h_to_d_gpu_ms:.3f} ms")
    print(f"D->H copy (GPU):        {d_to_h_gpu_ms:.3f} ms")
    print(f"Total host latency:     {total_host_latency_ms:.3f} ms")
    print(f"Full pipeline FPS:  {fps:.2f}")
    print("==============================")

    if fps >= 120:
        print("PASS: Transfer and inference pipeline is fast enough for 120+ FPS.")
    else:
        print("FAIL: Transfer and inference pipeline is below 120 FPS.")

    cu.cuMemFree(input_device)

    for device_mem in output_buffers.values():
        cu.cuMemFree(device_mem)

    for host_pointer in output_host_allocations:
        cu.cuMemFreeHost(host_pointer)

    cu.cuMemFreeHost(input_host)
    cu.cuStreamDestroy(stream)
    cu.cuDevicePrimaryCtxRelease(device)


if __name__ == "__main__":
    main()