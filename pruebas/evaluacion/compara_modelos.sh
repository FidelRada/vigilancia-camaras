#!/usr/bin/env bash
# Compara detectores en Frigate con el MISMO clip (cam1): yolov9-t-320 -> yolov9-s-320 -> SSDLite -> yolov9-t-320. EN SERIE.
# Uso: pruebas/evaluacion/compara_modelos.sh [segundos_de_medicion=120]
# No edita .env ni archivos versionados: MODELO_YOLO va en el entorno del comando y SSDLite usa una copia de config.yml en cache/
# montada con un override temporal (COMPOSE_EXTRA). Requisitos: pila de oficina arriba, >= 4 GiB disponibles y la suspension
# del equipo BLOQUEADA (con el detector en la iGPU, suspender/reanudar cuelga el driver i915).
# Datos sinteticos, un clip de prueba, una laptop, no extrapolables; no es medida de precision.
set -euo pipefail
RAIZ="$(cd "$(dirname "$0")/../.." && pwd)"; cd "$RAIZ"
DUR="${1:-120}"; CALENTAMIENTO=25; MUESTRA=10
SAL="${SALIDA:-$RAIZ/evidencia_D4/yolo_comparacion.txt}"
SSD_CFG=cache/config_ssdlite.yml; SSD_OVR=cache/override_ssdlite.yaml
TMPM="$(mktemp)"; export TMPM
trap 'rm -f "$SSD_OVR" "$SSD_CFG" "$TMPM"' EXIT   # temporales fuera de git, incluso si falla
libre() { /usr/bin/free -m | awk '/^Mem:/{print $7}'; }
[ "$(libre)" -ge 4096 ] || { echo "ERROR: menos de 4 GiB disponibles ($(libre) MiB)" >&2; exit 1; }
command -v systemd-inhibit >/dev/null && systemd-inhibit --list 2>/dev/null | grep -qE "sleep" || echo "AVISO: no hay inhibidor de suspension activo; suspender con la iGPU en uso cuelga el equipo" >&2
docker inspect condo_ofi_proxy >/dev/null 2>&1 || echo "AVISO: la oficina no esta arriba; los eventos quedan en la cola del conector" >&2

# Copia de config.yml con SOLO el bloque model: cambiado (configuracion original de SSDLite)
python3 - "$SSD_CFG" <<'PY'
import re,sys
t=open("servicios/frigate/config.yml").read()
nuevo="""model:
  path: /openvino-model/ssdlite_mobilenet_v2.xml
  labelmap_path: /openvino-model/coco_91cl_bkgr.txt
  width: 300
  height: 300
  input_tensor: nhwc
  input_pixel_format: bgr
"""
r=re.sub(r"^model:.*?(?=^\S)",nuevo,t,count=1,flags=re.S|re.M)
assert r!=t
open(sys.argv[1],"w").write(r)
PY
cat > "$SSD_OVR" <<'Y'
services:
  frigate:
    volumes:
      - ./cache/config_ssdlite.yml:/config/config.yml:ro
Y
echo "== diff config.yml vs copia SSDLite (solo debe cambiar model:) =="; diff servicios/frigate/config.yml "$SSD_CFG" || true

api() { docker exec condo_cam_frigate curl -s "127.0.0.1:5000$1"; }
mide() {  # $1 etiqueta
  local et="$1" t0 n=$((DUR/MUESTRA))
  sleep "$CALENTAMIENTO"; t0=$(date +%s)
  echo "### $et"
  api /api/config | python3 -c "import json,sys;m=json.load(sys.stdin)['model'];print('model:',{k:m.get(k) for k in ('model_type','path','width','labelmap_path','input_tensor','input_pixel_format')})"
  docker exec condo_cam_frigate sha256sum /openvino-model/ssdlite_mobilenet_v2.xml /modelos/detector.onnx 2>/dev/null | sed 's/  / /' || true
  docker logs condo_cam_frigate 2>&1 | grep -E "Loading OpenVINO|ERROR.*(detector|model)" | tail -2 | cut -c1-200 || true
  : > "${TMPM:-/tmp/m.$$}"
  for i in $(seq 1 "$n"); do
    api /api/stats | python3 -c "import json,sys;c=json.load(sys.stdin);d=list(c['detectors'].values())[0];k=c['cameras']['cam1'];print(d['inference_speed'],k['camera_fps'],k['detection_fps'],k['process_fps'])" >> "${TMPM:-/tmp/m.$$}"
    sleep "$MUESTRA"
  done
  python3 - "${TMPM:-/tmp/m.$$}" <<'PY'
import sys,statistics as s
f=[list(map(float,l.split())) for l in open(sys.argv[1]) if l.strip()]
for i,n in enumerate(("inference_speed_ms","camera_fps","detection_fps","process_fps")):
    v=[r[i] for r in f]; print(f"{n}: media={s.mean(v):.2f} min={min(v):.2f} max={max(v):.2f} muestras={len(v)}")
PY
  docker stats --no-stream --format 'docker stats frigate: CPU={{.CPUPerc}} RAM={{.MemUsage}}' condo_cam_frigate
  api "/api/events?after=$t0&limit=500" | python3 -c "
import json,sys,collections
e=json.load(sys.stdin); g=collections.defaultdict(list)
for x in e: g[x['label']].append(x['data'].get('top_score') or 0)
print('eventos:',len(e))
for l,v in sorted(g.items()): print(f'  {l}: n={len(v)} top_score max={max(v):.2f} mediana={sorted(v)[len(v)//2]:.2f}')
z=collections.Counter(z for x in e for z in x['zones']); print('  zonas:',dict(z))"
}
ciclo() {  # $1 etiqueta, resto: variables de entorno
  local et="$1"; shift
  [ "$(libre)" -ge 4096 ] || { echo "ERROR: menos de 4 GiB" >&2; exit 1; }
  env "$@" timeout 900 scripts/perfil.sh camaras >/dev/null
  mide "$et"
}
{
  echo "fecha: $(date -Is)  commit: $(git rev-parse --short HEAD)  duracion_por_modelo: ${DUR}s (+${CALENTAMIENTO}s de calentamiento)"
  ciclo "yolov9-t-320 (1)" MODELO_YOLO=yolov9-t-320
  ciclo "yolov9-s-320"     MODELO_YOLO=yolov9-s-320
  ciclo "SSDLite (imagen)" MODELO_YOLO=yolov9-t-320 COMPOSE_EXTRA="$SSD_OVR"
  ciclo "yolov9-t-320 (2)" MODELO_YOLO=yolov9-t-320
} 2>&1 | sed "s#$RAIZ#<raiz>#g;s#/home/[^ ]*#<ruta>#g" | tee "$SAL"
