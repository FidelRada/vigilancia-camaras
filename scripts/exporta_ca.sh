#!/usr/bin/env bash
# Deja la CA PUBLICA del proxy de camaras (certificado raiz de Caddy, nunca la clave) en un archivo para copiarlo a la oficina.
# La clave privada de la CA nunca sale del volumen del proxy. Requiere condo_cam_proxy en marcha.
# Uso: exporta_ca.sh [DESTINO]   (defecto: cache/exporta/camaras_root.crt; DESTINO puede ser un archivo o una carpeta)
# Modo simulado (las dos pilas en esta computadora): `exporta_ca.sh ../oficina/cache/ca/camaras_root.crt` entrega la CA a la oficina.
set -eu
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
DEST="${1:-$RAIZ/cache/exporta/camaras_root.crt}"; [ -d "$DEST" ] && DEST="$DEST/camaras_root.crt"
mkdir -p "$(dirname "$DEST")"
for i in $(seq 1 30); do
  docker exec condo_cam_proxy test -f /data/caddy/pki/authorities/local/root.crt 2>/dev/null && break; sleep 1
done
docker cp condo_cam_proxy:/data/caddy/pki/authorities/local/root.crt "$DEST"
chmod 644 "$DEST"; chmod 755 "$(dirname "$DEST")"
openssl x509 -in "$DEST" -noout -subject -enddate
echo "CA publica de camaras en: $DEST (copiala a oficina/cache/ca/camaras_root.crt y ejecuta oficina/scripts/importa_ca.sh)"
