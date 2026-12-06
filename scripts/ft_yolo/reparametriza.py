"""Reparametriza yolov9-s (train_dual) a gelan-s de inferencia (equivale a tools/reparameterization.ipynb).
Uso: reparametriza.py <best.pt> <salida.pt>   (ejecutar desde /opt/yolov9)
Quita la rama auxiliar: model.N (N<22) se copia igual; la cabeza dual (idx 22) toma cv4/cv5/dfl2 de idx+7.
"""
import sys

import torch
from models.yolo import Model

entrada, salida = sys.argv[1], sys.argv[2]
ckpt = torch.load(entrada, map_location="cpu", weights_only=False)
origen = ckpt["model"].float().state_dict()
m = Model("./models/detect/gelan-s.yaml", ch=3, nc=80, anchors=3).eval()
m.names, m.nc = ckpt["model"].names, ckpt["model"].nc
sd, copiadas = m.state_dict(), 0
for k in sd:
    idx = int(k.split(".")[1])
    if idx < 22:
        kr = k
    elif f"model.{idx}.cv2." in k:
        kr = k.replace(f"model.{idx}.cv2.", f"model.{idx + 7}.cv4.")
    elif f"model.{idx}.cv3." in k:
        kr = k.replace(f"model.{idx}.cv3.", f"model.{idx + 7}.cv5.")
    elif f"model.{idx}.dfl." in k:
        kr = k.replace(f"model.{idx}.dfl.", f"model.{idx + 7}.dfl2.")
    else:
        raise SystemExit(f"clave sin correspondencia: {k}")
    assert sd[k].shape == origen[kr].shape, (k, kr)
    sd[k].copy_(origen[kr])
    copiadas += 1
print(f"reparametrización: {copiadas} tensores copiados, sin claves huérfanas")
torch.save({"model": m.half(), "optimizer": None, "best_fitness": None, "ema": None,
            "updates": None, "opt": None, "git": None, "date": None, "epoch": -1}, salida)
