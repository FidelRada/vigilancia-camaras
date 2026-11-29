#!/usr/bin/env bash
# Despliega un servicio PROPIO (conector|proxy_cam): registra el ID de la imagen vigente como "anterior",
# reconstruye, levanta con --wait y, si el servicio no queda sano, invoca rollback.sh. No toca ajenos.
set -u
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"; cd "$RAIZ"
SVC="${1:?servicio}"
. "$RAIZ/scripts/enlace.sh"
IMG=$(docker compose -f compose.yaml -p condo_cam config --format json | python3 -c "import sys,json;print(json.load(sys.stdin)['services']['$SVC']['image'])")
mkdir -p cache/anterior
ANT=$(docker image inspect -f '{{.Id}}' "$IMG" 2>/dev/null || true)
[ -n "$ANT" ] && { echo "$ANT" > "cache/anterior/$SVC"; echo "$(date -Is) $SVC anterior=$ANT" >> devsecops/entorno/imagenes_registradas.log; }
docker compose -f compose.yaml -p condo_cam build "$SVC" >/dev/null 2>&1 || echo "build no disponible, se usa la imagen presente"
if ! docker compose -f compose.yaml -p condo_cam up -d --no-deps --wait --wait-timeout "${ESPERA:-60}" "$SVC"; then
  echo "DESPLIEGUE FALLIDO de $SVC: se revierte"; exec "$RAIZ/devsecops/rollback.sh" "$SVC"
fi
echo "despliegue de $SVC sano"
