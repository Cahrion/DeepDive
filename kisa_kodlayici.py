"""Whisper kodlayıcısının kısa pencereli, sabit boyutlu kopyasını üretir (DirectML hızlı kalsın diye dinamik değil).

Whisper kodlayıcısı her seferinde 30 sn'lik pencereyi (3000 mel karesi) işler; komutlar ise 2-5 sn. Bu betik
orijinal grafiği değiştirmeden yalnız boyutları kısaltır: girdi N kare, konum gömmesi ilk N/2 satır, şekil sabitleri N/2.
Ağırlıklar orijinalden kopyalanır (konum gömmesi dışında aynı).

Kullanım: python kisa_kodlayici.py 1000   -> modeller/onnx-turbo/encoder_model_fp16_1000.onnx"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

DIZIN = Path(__file__).parent / "modeller" / "onnx-turbo"


def uret(kare: int) -> Path:
    import onnx
    from onnx import numpy_helper
    yari = kare // 2
    m = onnx.load(str(DIZIN / "encoder_model_fp16.onnx"))
    g = m.graph
    g.input[0].type.tensor_type.shape.dim[2].dim_value = kare
    g.output[0].type.tensor_type.shape.dim[1].dim_value = yari
    for vi in list(g.value_info) + list(g.input) + list(g.output):
        for d in vi.type.tensor_type.shape.dim:
            if d.HasField("dim_value"):
                if d.dim_value == 3000:
                    d.dim_value = kare
                elif d.dim_value == 1500:
                    d.dim_value = yari
    for i, init in enumerate(g.initializer):
        if init.name == "embed_positions.weight":
            v = numpy_helper.to_array(init)[:yari]
            g.initializer[i].CopyFrom(numpy_helper.from_array(np.ascontiguousarray(v), init.name))
        elif init.data_type == onnx.TensorProto.INT64 and 0 < np.prod(init.dims) <= 8:
            v = numpy_helper.to_array(init)
            if np.any(v == 1500) or np.any(v == 3000):
                v = np.where(v == 1500, yari, np.where(v == 3000, kare, v)).astype(np.int64)
                g.initializer[i].CopyFrom(numpy_helper.from_array(v, init.name))
    for n in g.node:
        if n.op_type == "Constant":
            for a in n.attribute:
                if a.t and a.t.data_type == onnx.TensorProto.INT64 and 0 < np.prod(a.t.dims) <= 8:
                    v = numpy_helper.to_array(a.t)
                    if np.any(v == 1500) or np.any(v == 3000):
                        a.t.CopyFrom(numpy_helper.from_array(
                            np.where(v == 1500, yari, np.where(v == 3000, kare, v)).astype(np.int64)))
    hedef = DIZIN / f"encoder_model_fp16_{kare}.onnx"
    onnx.save(m, str(hedef))
    return hedef


if __name__ == "__main__":
    for k in sys.argv[1:] or ["1000"]:
        print(uret(int(k)))
