"""Builds a short-window, fixed-size copy of the Whisper encoder (static shapes keep DirectML fast).

The Whisper encoder always processes a 30 s window (3000 mel frames); commands are 2-5 s. This script keeps the
original graph and only shrinks shapes: input N frames, positional embedding first N/2 rows, shape constants N/2.
Weights are copied from the original (identical except the positional embedding).

Usage: python short_encoder.py 1000   -> models/onnx-turbo/encoder_model_fp16_1000.onnx"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

DIR = Path(__file__).parent / "models" / "onnx-turbo"


def build(frames: int) -> Path:
    import onnx
    from onnx import numpy_helper
    half = frames // 2
    m = onnx.load(str(DIR / "encoder_model_fp16.onnx"))
    g = m.graph
    for vi in list(g.value_info) + list(g.input) + list(g.output):
        for d in vi.type.tensor_type.shape.dim:
            if d.HasField("dim_value"):
                if d.dim_value == 3000:
                    d.dim_value = frames
                elif d.dim_value == 1500:
                    d.dim_value = half
    # after the loop: with frames=1500 the loop would halve them a second time
    g.input[0].type.tensor_type.shape.dim[2].dim_value = frames
    g.output[0].type.tensor_type.shape.dim[1].dim_value = half
    for i, init in enumerate(g.initializer):
        if init.name == "embed_positions.weight":
            v = numpy_helper.to_array(init)[:half]
            g.initializer[i].CopyFrom(numpy_helper.from_array(np.ascontiguousarray(v), init.name))
        elif init.data_type == onnx.TensorProto.INT64 and 0 < np.prod(init.dims) <= 8:
            v = numpy_helper.to_array(init)
            if np.any(v == 1500) or np.any(v == 3000):
                v = np.where(v == 1500, half, np.where(v == 3000, frames, v)).astype(np.int64)
                g.initializer[i].CopyFrom(numpy_helper.from_array(v, init.name))
    for n in g.node:
        if n.op_type == "Constant":
            for a in n.attribute:
                if a.t and a.t.data_type == onnx.TensorProto.INT64 and 0 < np.prod(a.t.dims) <= 8:
                    v = numpy_helper.to_array(a.t)
                    if np.any(v == 1500) or np.any(v == 3000):
                        a.t.CopyFrom(numpy_helper.from_array(
                            np.where(v == 1500, half, np.where(v == 3000, frames, v)).astype(np.int64)))
    target = DIR / f"encoder_model_fp16_{frames}.onnx"
    onnx.save(m, str(target))
    return target


if __name__ == "__main__":
    for k in sys.argv[1:] or ["1000"]:
        print(build(int(k)))
