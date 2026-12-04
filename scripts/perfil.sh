#!/usr/bin/env bash
# Arranque del repo «camaras»: camaras | pipeline. Proyecto Compose condo_cam; el `down` NO lleva -v (se conservan los volumenes).
# Uso: perfil.sh camaras [servicio ...]  |  perfil.sh --seco camaras (solo valida)  |  perfil.sh pipeline (apaga la pila; los escaneres son efimeros)
# Orden de arranque del sistema distribuido: PRIMERO la oficina y despues las camaras (si no, la cola del conector retiene los eventos).
# Cerrojo flock propio (.pila.lock) para que dos arranques no se pisen. Exige >= 2 GiB libres para arrancar (Frigate).
set -eu
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"; cd "$RAIZ"
if [ -z "${CONDO_CAM_LOCK:-}" ]; then
  exec 9>"$RAIZ/.pila.lock"; flock -w 600 9 || { echo "ERROR: otro arranque tiene el cerrojo .pila.lock" >&2; exit 1; }
  export CONDO_CAM_LOCK=1
fi
. "$RAIZ/scripts/enlace.sh"
P=condo_cam
CF=(-f compose.yaml); for x in ${COMPOSE_EXTRA:-}; do CF+=(-f "$x"); done
SECO=0; [ "${1:-}" = "--seco" ] && { SECO=1; shift; }
PERFIL="${1:-}"; shift || true
case "$PERFIL" in camaras|pipeline) ;; *) echo "perfil invalido: '$PERFIL' (camaras|pipeline)" >&2; exit 2;; esac
for s in gitleaks semgrep trivy; do
  if [ -n "$(docker ps -q --filter "label=com.docker.compose.project=$P" --filter "label=com.docker.compose.service=$s")" ]; then
    echo "ERROR: hay un contenedor del perfil pipeline ('$s') encendido; no se mezclan perfiles." >&2; exit 1
  fi
done
if [ "$SECO" = 0 ]; then
  docker compose "${CF[@]}" -p "$P" --profile pipeline down --remove-orphans
fi
if [ "$PERFIL" = camaras ]; then
  if [ "$SECO" = 0 ] && ss -ltn | awk '{print $4}' | grep -qE "[:.]$PUERTO_CAMARAS$"; then echo "ERROR: el puerto $PUERTO_CAMARAS esta ocupado" >&2; exit 1; fi
  for f in mqtt_conector_password mqtt_frigate_password mosquitto_passwd odoo_bot_api_key token_clip_servicio; do
    [ -s "secrets/$f" ] || { echo "ERROR: falta secrets/$f (scripts/gen_secrets.sh; odoo_bot_api_key se copia de la oficina)" >&2; exit 1; }
  done
  [ -s cache/ca/oficina_root.crt ] || echo "aviso: falta cache/ca/oficina_root.crt (CA de la oficina; scripts/importa_ca.sh). Sin ella el conector no verifica a Odoo y la cola retiene los eventos." >&2
fi
# Modelo YOLOv9 (solo al arrancar camaras): nombre valido, archivo presente y hash igual al de devsecops/entorno/modelos.lock
if [ "$PERFIL" = camaras ] && [ "$SECO" = 0 ]; then
  M="${MODELO_YOLO:-yolov9-t-320}"
  [[ "$M" =~ ^yolov9-[tsmce]-320$ ]] || { echo "ERROR: MODELO_YOLO='$M' invalido (yolov9-[tsmce]-320). Ver .env.ejemplo y scripts/exporta_yolo.sh" >&2; exit 1; }
  [ -s "cache/modelos/$M.onnx" ] || { echo "ERROR: falta cache/modelos/$M.onnx; generalo con scripts/exporta_yolo.sh" >&2; exit 1; }
  esperado=$(awk -v m="$M" '$1==m { for (i=2;i<=NF;i++) if ($i ~ /^onnx_sha256=/) { sub(/^onnx_sha256=/,"",$i); print $i } }' devsecops/entorno/modelos.lock)
  [[ "$esperado" =~ ^[0-9a-f]{64}$ ]] || { echo "ERROR: devsecops/entorno/modelos.lock no tiene un onnx_sha256 valido para $M (PENDIENTE o ausente); ejecuta scripts/exporta_yolo.sh" >&2; exit 1; }
  real=$(sha256sum "cache/modelos/$M.onnx" | awk '{print $1}')
  [ "$real" = "$esperado" ] || { echo "ERROR: el sha256 de cache/modelos/$M.onnx ($real) no coincide con modelos.lock ($esperado); regeneralo con scripts/exporta_yolo.sh" >&2; exit 1; }
fi
docker compose "${CF[@]}" -p "$P" --profile "$PERFIL" config >/dev/null
echo "perfil $PERFIL (ENLACE=$ENLACE): configuracion valida"
[ "$SECO" = 1 ] && exit 0
[ "$PERFIL" = pipeline ] && exit 0
libre=$(/usr/bin/free -m | awk '/^Mem:/{print $7}')
[ "$libre" -ge 2048 ] || { echo "ERROR: solo hay ${libre} MiB libres; hacen falta 2048" >&2; exit 1; }
crea_red_enlace
"$RAIZ/scripts/revisa_reloj.sh" || true       # solo avisa; nunca bloquea
docker compose "${CF[@]}" -p "$P" --profile "$PERFIL" up -d --wait "$@"
echo "camaras arriba. Proxy de camaras: https://$( [ "$ENLACE" = lan ] && echo "$IP_CAMARAS" || echo 127.0.0.1 ):$PUERTO_CAMARAS (solo GET /clip/<id>). Siguiente: scripts/exporta_ca.sh y copiar la CA a la oficina."
