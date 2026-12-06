"""Prepara el dataset de la prueba de humo (dentro del contenedor, sin red).

1) extrae N fotogramas espaciados del clip de dominio público;
2) pseudo-etiqueta con el ONNX base (umbral 0,5; solo person=0, car=2, cat=15, dog=16);
3) divide 80/20 y escribe el YAML con los 80 nombres COCO.
Uso: prepara_datos.py <clip.mp4> <modelo.onnx> <salida> <N>
Las pseudo-etiquetas NO son etiquetado humano: solo repiten lo que ya ve el modelo base.
"""
import sys
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort
import yaml

clip, onnx_ruta, salida, n = sys.argv[1], sys.argv[2], Path(sys.argv[3]), int(sys.argv[4])
SZ, UMBRAL, CLASES = 320, 0.5, {0, 2, 15, 16}

s = ort.InferenceSession(onnx_ruta, providers=["CPUExecutionProvider"])
entrada = s.get_inputs()[0].name
cap = cv2.VideoCapture(clip)
total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
idxs = [int(total * (i + 0.5) / n) for i in range(n)]
for d in ("train", "val"):
    (salida / "images" / d).mkdir(parents=True, exist_ok=True)
    (salida / "labels" / d).mkdir(parents=True, exist_ok=True)

resumen = {}
for k, fi in enumerate(idxs):
    cap.set(cv2.CAP_PROP_POS_FRAMES, fi)
    ok, f = cap.read()
    if not ok:
        continue
    h, w = f.shape[:2]
    r = SZ / max(h, w)  # letterbox con relleno gris (igual que verifica.py)
    nh, nw = round(h * r), round(w * r)
    lienzo = np.full((SZ, SZ, 3), 114, np.uint8)
    lienzo[:nh, :nw] = cv2.resize(f, (nw, nh))
    x = lienzo[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255.0
    o = s.run(None, {entrada: x})[0][0]  # [84, 2100]: cx,cy,w,h + 80 clases
    cajas, confs, cls = [], [], []
    for cid in CLASES:
        sc = o[4 + cid]
        for j in np.where(sc >= UMBRAL)[0]:
            cx, cy, bw, bh = o[:4, j] / r  # a píxeles de la imagen original
            cajas.append([float(cx - bw / 2), float(cy - bh / 2), float(bw), float(bh)])
            confs.append(float(sc[j]))
            cls.append(cid)
    lineas = []
    if cajas:
        # NMS por clase (offset de clase para no mezclar)
        mantener = cv2.dnn.NMSBoxes(cajas, confs, UMBRAL, 0.5)
        for j in np.array(mantener).flatten():
            x0, y0, bw, bh = cajas[j]
            cx, cy = (x0 + bw / 2) / w, (y0 + bh / 2) / h
            lineas.append(f"{cls[j]} {min(max(cx,0),1):.6f} {min(max(cy,0),1):.6f} {min(bw/w,1):.6f} {min(bh/h,1):.6f}")
            resumen[cls[j]] = resumen.get(cls[j], 0) + 1
    # val: cada 5.º fotograma (20 %), el resto train (80 %)
    d = "val" if k % 5 == 4 else "train"
    nombre = f"clip_f{fi:05d}"
    cv2.imwrite(str(salida / "images" / d / f"{nombre}.jpg"), f)
    (salida / "labels" / d / f"{nombre}.txt").write_text("\n".join(lineas) + ("\n" if lineas else ""))

# nombres COCO-80 desde el propio repo YOLOv9 (data/coco.yaml)
nombres = yaml.safe_load(open("/opt/yolov9/data/coco.yaml"))["names"]
assert len(nombres) == 80 and nombres[0] == "person" and nombres[2] == "car" and nombres[15] == "cat" and nombres[16] == "dog"
yaml.safe_dump({"path": "/datos", "train": "images/train", "val": "images/val", "nc": 80, "names": nombres},
               open(salida / "ft_humo.yaml", "w"), sort_keys=False, allow_unicode=True)
ntr = len(list((salida / "images" / "train").glob("*.jpg")))
nva = len(list((salida / "images" / "val").glob("*.jpg")))
print(f"fotogramas: train={ntr} val={nva}; cajas por clase COCO (0 person,2 car,15 cat,16 dog): {resumen}")
