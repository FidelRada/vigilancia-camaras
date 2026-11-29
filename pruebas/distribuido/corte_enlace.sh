#!/usr/bin/env bash
# Prueba de corte del enlace (modo simulado, las dos pilas arriba, oficina primero): la oficina queda inaccesible SEGUNDOS segundos mientras el
# simulador de Frigate publica el escenario ESC-24 (250 objetos distintos, 1000 mensajes); al volver, la cola del conector debe entregar
# 250/250 incidencias, distintas y sin duplicados, y `fallidos` no debe crecer (D3: la oficina inaccesible no agota el tope de reintentos).
# Uso: pruebas/distribuido/corte_enlace.sh [SEGUNDOS=300]      Salida: 0 si se cumple; el registro sale por la salida estandar.
# Metodo: detiene Frigate real (menos ruido), recrea el conector apuntando al simulador (ORIGEN=simulador, archivo temporal de override, sin
# secretos), levanta el simulador como contenedor temporal condo_cam_simtmp (misma imagen del conector, usuario MQTT `frigate`), corta el enlace
# deteniendo condo_ofi_proxy, y al terminar (o ante un error) lo restaura TODO: proxy, conector normal, Frigate real y sin simulador.
# Cifras de una laptop, no extrapolables. Solo para ENLACE=simulado.
set -u
RAIZ="$(cd "$(dirname "$0")/../.." && pwd)"; cd "$RAIZ"; . scripts/enlace.sh
SEG="${1:-300}"; PREFIJO="c$(date +%H%M%S)-"
# Fecha del escenario distinta en cada corrida (el conector suprime eventos de una fecha/camara ya vista: repetir 2033-02-03 daria 0 incidencias nuevas).
FECHA=$(date -u -d "2033-01-01 + $(( $(date +%s) / 60 % 3000 )) days" +%F)
[ "$ENLACE" = simulado ] || { echo "solo para ENLACE=simulado" >&2; exit 2; }
for c in condo_ofi_postgres condo_ofi_proxy condo_cam_conector condo_cam_mosquitto; do
  [ "$(docker inspect -f '{{.State.Health.Status}}' $c 2>/dev/null)" = healthy ] || { echo "falta $c sano: levanta oficina y camaras primero" >&2; exit 2; }
done
q() { docker exec condo_ofi_postgres psql -U odoo -d condo_dist -tAc "$1"; }
est() { docker exec condo_cam_conector python -c "
import urllib.request,json;d=json.load(urllib.request.urlopen('http://10.78.2.10:8000/estado'));print({k:d[k] for k in ['cola','fallidos','entregados','reintentos','incidencias_emitidas','mensajes']})"; }
OV="$(mktemp)"; printf 'services:\n  conector:\n    environment:\n      FRIGATE_URL: http://frigate-sim:5001\n      ORIGEN: simulador\n' > "$OV"
restaura() {
  docker start condo_ofi_proxy >/dev/null 2>&1
  docker rm -f condo_cam_simtmp >/dev/null 2>&1
  docker compose -f compose.yaml -p condo_cam up -d --no-deps conector >/dev/null 2>&1
  docker start condo_cam_frigate >/dev/null 2>&1
  rm -f "$OV"
}
trap restaura EXIT
docker stop condo_cam_frigate >/dev/null
docker compose -f compose.yaml -f "$OV" -p condo_cam up -d --no-deps --force-recreate conector >/dev/null
docker run -d --name condo_cam_simtmp --network condo_cam_core --network-alias frigate-sim --read-only --entrypoint python \
  -e MQTT_USUARIO=frigate -e MQTT_HOST=mosquitto -e ESCENARIOS=/app/sim/escenarios -e MQTT_CLAVE=/run/secrets/m \
  -v "$RAIZ/servicios/simulador:/app/sim:ro" -v "$RAIZ/comun:/app/comun:ro" -v "$RAIZ/secrets/mqtt_frigate_password:/run/secrets/m:ro" \
  condo_cam_conector:0.3.0 /app/sim/sim_server.py >/dev/null
for i in $(seq 1 30); do est >/dev/null 2>&1 && break; sleep 2; done
sleep 5
echo "inicio $(date -Is) prefijo=$PREFIJO fecha=$FECHA segundos=$SEG incidencias_previas=$(q "select count(*) from condo_incidencia")"; est
FALL0=$(est | sed -n "s/.*'fallidos': \([0-9]*\).*/\1/p")      # fallidos de corridas anteriores: se compara contra este valor
docker stop -t 5 condo_ofi_proxy >/dev/null; T0=$(date +%s); echo "t=0 proxy de la oficina detenido (enlace cortado)"
docker exec condo_cam_simtmp python -c "
import urllib.request,json
r=urllib.request.Request('http://127.0.0.1:5001/control/reproducir',json.dumps({'escenario':'ESC-24','fecha':'$FECHA','prefijo':'$PREFIJO'}).encode(),{'Content-Type':'application/json'})
print(urllib.request.urlopen(r).read())"
N="select count(*) from condo_incidencia where frigate_id like '%-$PREFIJO%'"
while [ $(( $(date +%s) - T0 )) -lt "$SEG" ]; do sleep 30; echo "t=$(( $(date +%s) - T0 )) s: $(est) en_odoo=$(q "$N")"; done
docker start condo_ofi_proxy >/dev/null; T1=$(date +%s); echo "t=$(( T1 - T0 )) s: enlace restablecido"
for i in $(seq 1 90); do sleep 10; e=$(est); echo "+$(( $(date +%s) - T1 )) s: $e en_odoo=$(q "$N")"; echo "$e" | grep -q "'cola': 0," && break; done
D=$(q "select count(distinct frigate_id) from condo_incidencia where frigate_id like '%-$PREFIJO%'")
F=$(q "$N")
DUP=$(q "select count(*) from (select frigate_id,regla_id from condo_incidencia where frigate_id like '%-$PREFIJO%' group by 1,2 having count(*)>1) x")
FALL=$(est | sed -n "s/.*'fallidos': \([0-9]*\).*/\1/p")
echo "RESULTADO distintas=$D filas=$F duplicadas=$DUP fallidos=$FALL"
if [ "$D" = 250 ] && [ "$F" = 250 ] && [ "$DUP" = 0 ] && [ "${FALL:-x}" = "$FALL0" ]; then echo "OK 250/250, 0 duplicados, ningun fallido nuevo"; exit 0; fi
echo "FALLA"; exit 1
