"""Inferencia del ONNX ajustado sobre fotogramas de validación; imprime detecciones y confianzas.
Uso: inferencia_val.py <modelo.onnx> <carpeta_images_val> [max]"""
import sys
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

NOMBRES = {0: "person", 2: "car", 15: "cat", 16: "dog"}
ruta, carpeta, mx = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 3
s = ort.InferenceSession(ruta, providers=["CPUExecutionProvider"])
nombre_in = s.get_inputs()[0].name
for im in sorted(carpeta.glob("*.jpg"))[:mx]:
    f = cv2.imread(str(im)); h, w = f.shape[:2]; r = 320 / max(h, w)
    lienzo = np.full((320, 320, 3), 114, np.uint8)
    lienzo[:round(h * r), :round(w * r)] = cv2.resize(f, (round(w * r), round(h * r)))
    o = s.run(None, {nombre_in: lienzo[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255.0})[0][0]
    partes = []
    for cid, n in NOMBRES.items():
        c = o[4 + cid]
        partes.append(f"{n}: max={c.max():.3f} (>0.5: {int((c > 0.5).sum())} candidatos)")
    print(f"{im.name}: " + "; ".join(partes))
