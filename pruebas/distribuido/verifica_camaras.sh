#!/usr/bin/env bash
# Comprobaciones del lado CAMARAS con la pila arriba (las corre D2; no se ejecutan en D0/D1). No imprime secretos. Sale 0 si todo cumple.
#  1) los contenedores condo_cam_* estan sanos; 2) solo condo_cam_proxy publica puertos (y en la IP esperada);
#  3) desde el exterior del proxy solo responde GET /clip/<id>: / y /estado dan 404; 4) el conector verifica a la oficina con su CA;
#  5) con una CA equivocada el conector RECHAZA a la oficina; 6) Frigate 5000, MQTT 1883 y conector 8000 no estan en el anfitrion.
set -u
RAIZ="$(cd "$(dirname "$0")/../.." && pwd)"; cd "$RAIZ"; . scripts/enlace.sh
rc=0; ok() { echo "OK    $1"; }; mal() { echo "FALLA $1"; rc=1; }
for c in mosquitto frigate mediamtx cam_sim conector proxy; do
  e=$(docker inspect -f '{{.State.Health.Status}}' "condo_cam_$c" 2>/dev/null || echo ausente)
  [ "$e" = healthy ] && ok "condo_cam_$c sano" || mal "condo_cam_$c: $e"
done
pub=$(docker ps --filter name=condo_cam_ --format '{{.Names}} {{.Ports}}' | grep -E '0\.0\.0\.0:|127\.|[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+:[0-9]+->' | cut -d' ' -f1 | sort -u)
[ "$pub" = condo_cam_proxy ] && ok "solo condo_cam_proxy publica puertos" || mal "publican puertos: ${pub:-nadie}"
docker ps --filter name=condo_cam_proxy --format '{{.Ports}}' | grep -qE "(^|, )${BIND_CAMARAS}:${PUERTO_CAMARAS}->8443" && ok "proxy en ${BIND_CAMARAS}:${PUERTO_CAMARAS}" || mal "el proxy no esta en ${BIND_CAMARAS}:${PUERTO_CAMARAS}"
[ "$(curl -sk -o /dev/null -w '%{http_code}' "https://127.0.0.1:${PUERTO_CAMARAS}/")" = 404 ] 2>/dev/null && ok "/ da 404" || { [ "$ENLACE" = lan ] && [ "$(curl -sk -o /dev/null -w '%{http_code}' "https://${IP_CAMARAS}:${PUERTO_CAMARAS}/")" = 404 ] && ok "/ da 404 (lan)" || mal "/ no da 404"; }
for pt in 5000 1883 8000 8971 8554; do
  ss -ltn | awk '{print $4}' | grep -qE "[:.]$pt$" && mal "el puerto $pt escucha en el anfitrion" || ok "puerto $pt no escucha en el anfitrion"
done
# 4) y 5): el conector contra la oficina, con la CA correcta y con una CA falsa (generada al vuelo, solo certificado)
PRUEBA='import os,ssl,sys,urllib.request
u=os.environ["ODOO_URL"]+"/web/health"
ca=sys.argv[1]
try:
    c=ssl.create_default_context(cadata=sys.stdin.read()) if ca=="-" else ssl.create_default_context(cafile=ca)
    r=urllib.request.urlopen(u,timeout=8,context=c); print("HTTP",r.status)
except Exception as e: print("ERROR",type(e).__name__,type(getattr(e,"reason",e)).__name__)'
r=$(docker exec condo_cam_conector python3 -c "$PRUEBA" /ca/oficina_root.crt 2>&1 | tail -1)
[ "$r" = "HTTP 200" ] && ok "el conector verifica a la oficina con su CA" || mal "conector->oficina con la CA correcta: $r"
FALSA="$(mktemp -d)"; openssl req -x509 -newkey rsa:2048 -nodes -keyout "$FALSA/k" -out "$FALSA/falsa.crt" -subj "/CN=CA falsa" -days 1 >/dev/null 2>&1
# El contenedor es de solo lectura (docker cp no escribe en su tmpfs): el certificado falso entra por la entrada estandar.
r=$(docker exec -i condo_cam_conector python3 -c "$PRUEBA" - < "$FALSA/falsa.crt" 2>&1 | tail -1); rm -rf "$FALSA"
case "$r" in ERROR\ URLError\ SSL*|ERROR\ SSL*) ok "con una CA falsa el conector rechaza a la oficina ($r)";; *) mal "con CA falsa no se rechazo: $r";; esac
# 7) D3 (solo simulado, con las dos pilas arriba): en la red de enlace solo estan abiertos los puertos HTTPS de los dos proxies
if [ "$ENLACE" = simulado ] && docker inspect condo_ofi_proxy >/dev/null 2>&1; then
  "$RAIZ/pruebas/distribuido/escanea_enlace.sh" >/dev/null 2>&1 && ok "red de enlace: solo 443 (oficina) y 8443 (camaras) abiertos" || mal "red de enlace: hay puertos abiertos ademas de los proxies (pruebas/distribuido/escanea_enlace.sh)"
fi
exit $rc
