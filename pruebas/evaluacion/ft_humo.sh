#!/usr/bin/env bash
# Prueba de HUMO de fine-tuning de YOLOv9-s (1 época, CPU, ~25 fotogramas del clip público, pseudo-etiquetas).
# Demuestra que la cadena funciona; NO mejora el modelo. Diseño: docs/FINE_TUNING_YOLO.md.
# Requisitos: Docker y cache/modelos/yolov9-t-320.onnx (scripts/exporta_yolo.sh t); la imagen de entrenamiento se construye sola.
# Salida: cache/modelos/yolov9-s-ft-humo-320.onnx (fuera de git), runs/ft_humo (fuera de git).
set -euo pipefail

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$RAIZ"
N="${N_FOTOGRAMAS:-25}"; IMG="camaras-ft-yolo:1"
PESOS="$RAIZ/cache/pesos"; MODELOS="$RAIZ/cache/modelos"
DATOS="$RAIZ/datasets/ft_humo"; RUNS="$RAIZ/runs"
PT="$PESOS/yolov9-s.pt"
URL="https://github.com/WongKinYiu/yolov9/releases/download/v0.1/yolov9-s.pt"
UIDGID="$(id -u):$(id -g)"
mkdir -p "$PESOS" "$MODELOS" "$DATOS" "$RUNS"

ram() {  # aborta si hay menos de 5 GiB disponibles
  local d; d=$(/usr/bin/free -m | awk '/^Mem:/{print $7}')
  [ "$d" -ge 5120 ] || { echo "RAM disponible ${d} MiB < 5120; aborto" >&2; exit 1; }
}
t0=$(date +%s)

[ -s "$MODELOS/yolov9-t-320.onnx" ] || { echo "falta $MODELOS/yolov9-t-320.onnx (scripts/exporta_yolo.sh t)" >&2; exit 1; }
# (la imagen de entrenamiento es autocontenida: no depende de la de exportación)

# 1) Pesos SIN convertir (confianza en el primer uso: se imprime el sha256)
[ -s "$PT" ] || curl -fsSL -o "$PT" "$URL"
echo "sha256 yolov9-s.pt: $(sha256sum "$PT" | cut -d' ' -f1)"

# 2) Imagen de entrenamiento (builder clásico, con red solo para construir)
ram
docker image inspect "$IMG" >/dev/null 2>&1 || docker build --memory 3g -t "$IMG" scripts/ft_yolo

# 3) Datos: fotogramas + pseudo-etiquetas (sin red)
rm -rf "$DATOS" "$RUNS/ft_humo"; mkdir -p "$DATOS"
docker run --rm --network none --memory 2g --cpus 2 --user "$UIDGID" \
  -v "$DATOS:/datos" -v "$RAIZ/scripts/ft_yolo:/ft:ro" \
  -v "$RAIZ/servicios/frigate/datos:/clip:ro" -v "$MODELOS/yolov9-t-320.onnx:/base.onnx:ro" \
  "$IMG" python -I /ft/prepara_datos.py /clip/clip_peatonal_h264.mp4 /base.onnx /datos "$N"

# 4) Entrenamiento: 1 época, CPU, lote 2, sin red; RAM pico muestreada con docker stats
ram
( while sleep 5; do docker stats --no-stream --format '{{.MemUsage}}' ft_humo_train 2>/dev/null || true; done ) \
  > "$RUNS/ft_humo_mem.txt" &
MON=$!
t1=$(date +%s)
nice -n 19 timeout 90m docker run --rm --name ft_humo_train --network none --memory 6g --cpus 6 \
  --user "$UIDGID" -e HOME=/tmp -v "$DATOS:/datos" -v "$RUNS:/runs" -v "$PT:/pesos/yolov9-s.pt:ro" "$IMG" \
  python train_dual.py --device cpu --batch 2 --workers 0 --img 320 --epochs 1 \
    --data /datos/ft_humo.yaml --cfg models/detect/yolov9-s.yaml --weights /pesos/yolov9-s.pt \
    --hyp hyp.scratch-high.yaml --project /runs --name ft_humo --exist-ok --close-mosaic 0 --noplots --seed 0
t2=$(date +%s); kill "$MON" 2>/dev/null || true
echo "tiempo de entrenamiento: $((t2 - t1)) s"
echo "RAM pico (docker stats): $(sed 's# /.*##' "$RUNS/ft_humo_mem.txt" | awk '{v=$1; u=v; gsub(/[0-9.]/,"",u); n=v+0; if(u=="GiB")n*=1024; if(u=="KiB")n/=1024; if(n>m)m=n} END{printf "%.0f MiB", m}')"
echo "--- results.csv ---"; cat "$RUNS/ft_humo/results.csv"

# 5) Reparametrizar, exportar a ONNX 320 y verificar (sin red)
ram
docker run --rm --network none --memory 4g --cpus 4 --user "$UIDGID" -e HOME=/tmp \
  -v "$MODELOS:/out" -v "$RUNS:/runs:ro" -v "$DATOS:/datos:ro" \
  -v "$RAIZ/scripts/ft_yolo:/ft:ro" -v "$RAIZ/scripts/exporta_yolo:/exp:ro" \
  -v "$RAIZ/servicios/frigate/datos:/clip:ro" "$IMG" sh /ft/entrena_interno.sh

echo "sha256 onnx ajustado: $(sha256sum "$MODELOS/yolov9-s-ft-humo-320.onnx" | cut -d' ' -f1)"
echo "tiempo total: $(( $(date +%s) - t0 )) s"
