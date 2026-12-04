"""Verifica el ONNX: entrada, salida e inferencia de humo sobre fotogramas del clip."""
import sys
import cv2
import numpy as np
import onnx
import onnxruntime as ort

ruta, sz, clip = sys.argv[1], int(sys.argv[2]), sys.argv[3]
onnx.checker.check_model(onnx.load(ruta))
s = ort.InferenceSession(ruta, providers=["CPUExecutionProvider"])
ent, sal = s.get_inputs()[0], s.get_outputs()[0]
print(f"entrada: {ent.name} {ent.shape} {ent.type}")
print(f"salida: {sal.name} {sal.shape} {sal.type}")
assert list(ent.shape) == [1, 3, sz, sz] and ent.type == "tensor(float)", "entrada inesperada"

cap = cv2.VideoCapture(clip)
n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
mejor = 0.0
for i in range(5):
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(n * (i + 0.5) / 5))
    ok, f = cap.read()
    if not ok:
        continue
    h, w = f.shape[:2]
    r = sz / max(h, w)  # letterbox con relleno gris
    nh, nw = round(h * r), round(w * r)
    lienzo = np.full((sz, sz, 3), 114, np.uint8)
    lienzo[:nh, :nw] = cv2.resize(f, (nw, nh))
    x = lienzo[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255.0
    o = s.run(None, {ent.name: x})[0]
    if i == 0:
        print("forma de salida real:", o.shape)
    persona = o[0, 4 + 0, :]  # clase 0 = person
    cnt = int((persona > 0.5).sum())
    mejor = max(mejor, float(persona.max()))
    print(f"fotograma {i}: max conf person={persona.max():.3f}, candidatos>0.5: {cnt}")
print(f"HUMO {'OK' if mejor > 0.5 else 'SIN DETECCIONES'} (max person={mejor:.3f})")
