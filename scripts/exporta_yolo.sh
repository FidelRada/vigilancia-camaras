#!/usr/bin/env bash
# Exporta YOLOv9 (t|s|m|c|e) a ONNX para Frigate 0.18.2 (OpenVINO, yolo-generic,
# entrada nchw float 0-1, labelmap coco-80). Uso: scripts/exporta_yolo.sh <t|s|m|c|e> [320]
# Salida: cache/modelos/yolov9-<v>-<tam>.onnx. Sin buildx; contenedor sin red y limitado.
set -euo pipefail

V="${1:?uso: $0 <t|s|m|c|e> [tamaño]}"
SZ="${2:-320}"
case "$V" in t|s|m|c|e) ;; *) echo "variante inválida: $V" >&2; exit 2;; esac

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMG="camaras-exporta-yolo:1"
PESOS="$RAIZ/cache/pesos"; MODELOS="$RAIZ/cache/modelos"
PT="$PESOS/yolov9-${V}-converted.pt"
URL="https://github.com/WongKinYiu/yolov9/releases/download/v0.1/yolov9-${V}-converted.pt"
mkdir -p "$PESOS" "$MODELOS"

# Protección de memoria: la máquina ya se colgó una vez
disp=$(/usr/bin/free -m | awk '/^Mem:/{print $7}')
if [ "$disp" -lt 4096 ]; then echo "RAM disponible ${disp} MiB < 4096; aborto" >&2; exit 1; fi

# Pesos (confianza en el primer uso: se imprime el sha256)
[ -s "$PT" ] || curl -fsSL -o "$PT" "$URL"

# Imagen (builder clásico)
if ! docker image inspect "$IMG" >/dev/null 2>&1; then
  docker build --memory 3g -t "$IMG" "$RAIZ/scripts/exporta_yolo"
fi

disp=$(/usr/bin/free -m | awk '/^Mem:/{print $7}')
if [ "$disp" -lt 4096 ]; then echo "RAM disponible ${disp} MiB < 4096; aborto" >&2; exit 1; fi

nice -n 19 timeout 30m docker run --rm --network none --memory 3g --cpus 4 \
  --user "$(id -u):$(id -g)" \
  -v "$MODELOS:/out" -v "$PESOS:/pesos:ro" \
  -v "$RAIZ/scripts/exporta_yolo:/verif:ro" \
  -v "$RAIZ/servicios/frigate/datos:/clip:ro" \
  "$IMG" sh /verif/interno.sh "$V" "$SZ"

echo "sha256 .pt   : $(sha256sum "$PT")"
echo "sha256 .onnx : $(sha256sum "$MODELOS/yolov9-${V}-${SZ}.onnx")"
