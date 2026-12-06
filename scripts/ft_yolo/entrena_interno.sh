#!/bin/sh
# Se ejecuta DENTRO del contenedor de entrenamiento (sin red): reparametriza, exporta y verifica.
set -eu
export HOME=/tmp
W=/tmp/trabajo; mkdir -p "$W"; cd /opt/yolov9
PYTHONPATH=/opt/yolov9 python /ft/reparametriza.py /runs/ft_humo/weights/best.pt "$W/yolov9-s-ft-humo.pt"
python export.py --weights "$W/yolov9-s-ft-humo.pt" --imgsz 320 --include onnx --simplify --device cpu
cp "$W/yolov9-s-ft-humo.onnx" /out/yolov9-s-ft-humo-320.onnx
python -I /exp/verifica.py /out/yolov9-s-ft-humo-320.onnx 320 /clip/clip_peatonal_h264.mp4
python -I /ft/inferencia_val.py /out/yolov9-s-ft-humo-320.onnx /datos/images/val 3
