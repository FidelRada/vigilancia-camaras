#!/bin/sh
# Se ejecuta DENTRO del contenedor: interno.sh <t|s|m|c|e> <imgsz>
set -eu
V="$1"; SZ="$2"
W=/tmp/trabajo; mkdir -p "$W"; export HOME=/tmp
cp "/pesos/yolov9-${V}-converted.pt" "$W/yolov9-${V}.pt"
cd /opt/yolov9
python export.py --weights "$W/yolov9-${V}.pt" --imgsz "$SZ" --include onnx --simplify --device cpu
cp "$W/yolov9-${V}.onnx" "/out/yolov9-${V}-${SZ}.onnx"
python -I /verif/verifica.py "/out/yolov9-${V}-${SZ}.onnx" "$SZ" /clip/clip_peatonal_h264.mp4
