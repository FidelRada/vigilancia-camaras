#!/usr/bin/env bash
# D3: desde un contenedor auxiliar en la red de enlace (modo simulado) escanea TODOS los miembros, puertos 1-10000, y exige que lo unico abierto
# sean el 443 de condo_ofi_proxy y el 8443 de condo_cam_proxy. Falla (codigo 1) si algun otro puerto responde (p. ej. Odoo 8069/8072 o el conector 8000).
# Uso: pruebas/distribuido/escanea_enlace.sh   (con las dos pilas arriba). Reutiliza la imagen del conector (Python); no instala nada.
set -u
RED=condo_dist_enlace
docker network inspect "$RED" >/dev/null 2>&1 || { echo "no existe la red $RED (modo simulado con las dos pilas arriba)" >&2; exit 2; }
MIEMBROS=$(docker network inspect "$RED" --format '{{range .Containers}}{{.Name}}={{.IPv4Address}} {{end}}')
SAL=$(docker run --rm --network "$RED" -e MIEMBROS="$MIEMBROS" --entrypoint python condo_cam_conector:0.3.0 -c '
import os, socket, concurrent.futures as cf
def abierto(a):
    ip, p = a
    s = socket.socket(); s.settimeout(0.4)
    try: s.connect((ip, p)); return a
    except Exception: return None
    finally: s.close()
for m in os.environ["MIEMBROS"].split():
    nombre, ip = m.split("="); ip = ip.split("/")[0]
    with cf.ThreadPoolExecutor(200) as ex:
        ab = sorted(p for r in ex.map(abierto, [(ip, p) for p in range(1, 10001)]) if r for _, p in [r])
    print(nombre, ip, ab)
')
echo "$SAL"
# esperado: solo proxies, solo HTTPS; ningun otro miembro con puertos abiertos
MAL=0
while read -r nombre ip ab; do
  case "$nombre" in
    condo_ofi_proxy) [ "$ab" = "[443]" ] || { echo "FALLA: $nombre abre $ab (esperado [443])"; MAL=1; };;
    condo_cam_proxy) [ "$ab" = "[8443]" ] || { echo "FALLA: $nombre abre $ab (esperado [8443])"; MAL=1; };;
    *) [ "$ab" = "[]" ] || { echo "FALLA: $nombre abre $ab (no debe abrir nada en la red de enlace)"; MAL=1; };;
  esac
done <<< "$SAL"
[ "$MAL" = 0 ] && echo "OK: en la red de enlace solo estan abiertos 443 (oficina) y 8443 (camaras)"
exit $MAL
