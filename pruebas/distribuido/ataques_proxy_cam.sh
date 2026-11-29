#!/usr/bin/env bash
# D3: ataques contra el proxy de camaras (solo debe pasar GET /clip/<id> con token). Cada caso declara el codigo esperado; sale 1 si alguno difiere.
# Requiere la pila de camaras arriba (modo simulado: https://127.0.0.1:PUERTO_CAMARAS) y la CA de camaras exportada en ../oficina/cache/ca/camaras_root.crt
# (o CA_CAMARAS=ruta). El token se lee del archivo y NO se imprime. Un id valido pero inexistente da 404 «sin clip» DEL CONECTOR (llego con token valido).
set -u
RAIZ="$(cd "$(dirname "$0")/../.." && pwd)"; cd "$RAIZ"; . scripts/enlace.sh
CA="${CA_CAMARAS:-$RAIZ/../oficina/cache/ca/camaras_root.crt}"
[ "$ENLACE" = lan ] && B="https://$IP_CAMARAS:$PUERTO_CAMARAS" || B="https://127.0.0.1:$PUERTO_CAMARAS"
TOK=$(cat secrets/token_clip_servicio); rc=0
t() { # descripcion esperado [curl args...]
  d="$1"; e="$2"; shift 2
  r=$(curl -s --cacert "$CA" --path-as-is -o /dev/null -w '%{http_code}' --max-time 15 "$@"); [ "$r" = "$e" ] && m=OK || { m=FALLA; rc=1; }
  printf '%-6s %-52s esperado=%s obtenido=%s\n' "$m" "$d" "$e" "$r"
}
A=(-H "Authorization: Bearer $TOK")
t "POST /clip/x con token" 404 -X POST "$B/clip/x" "${A[@]}"
t "PUT /clip/x" 404 -X PUT "$B/clip/x" "${A[@]}"
t "DELETE /clip/x" 404 -X DELETE "$B/clip/x" "${A[@]}"
t "/estado con token" 404 "$B/estado" "${A[@]}"
t "/" 404 "$B/"
t "/latencia.csv" 404 "$B/latencia.csv" "${A[@]}"
t "/clip/ y /clip sin id" 404 "$B/clip/" "${A[@]}"
t "/Clip/x (mayusculas)" 404 "$B/Clip/x" "${A[@]}"
t "//clip/x (doble barra inicial)" 404 "$B//clip/x" "${A[@]}"
t "/clip//x (doble barra)" 404 "$B/clip//x" "${A[@]}"
t "/clip/../estado" 404 "$B/clip/../estado" "${A[@]}"
t "/clip/%2e%2e/estado (codificado)" 404 "$B/clip/%2e%2e/estado" "${A[@]}"
t "/clip/..%2festado" 404 "$B/clip/..%2festado" "${A[@]}"
t "/clip/x%2fy" 404 "$B/clip/x%2fy" "${A[@]}"
t "/clip/x%00" 404 "$B/clip/x%00" "${A[@]}"
t "/clip/x%0d%0a (CRLF)" 404 "$B/clip/x%0d%0aHost:x" "${A[@]}"
t "/clip/.x y /clip/..x (id con punto inicial)" 404 "$B/clip/..x" "${A[@]}"
t "id de 65 caracteres (fuera de la lista blanca)" 404 "$B/clip/$(printf 'a%.0s' $(seq 1 65))" "${A[@]}"
t "id con espacio codificado" 404 "$B/clip/x%20" "${A[@]}"
t "id con ; (lista blanca)" 404 "$B/clip/x;a" "${A[@]}"
t "/clip/x?a=1 (query: la rechaza el conector)" 400 "$B/clip/x?a=1" "${A[@]}"
t "sin token" 401 "$B/clip/x"
t "token incorrecto" 401 "$B/clip/x" -H "Authorization: Bearer incorrecto"
t "token vacio" 401 "$B/clip/x" -H "Authorization: Bearer "
t "esquema Basic" 401 "$B/clip/x" -H "Authorization: Basic YTpi"
t "token valido, id valido inexistente (llega al conector)" 404 "$B/clip/x" "${A[@]}"
[ "$rc" = 0 ] && echo "OK: el proxy de camaras solo deja pasar GET /clip/<id> con token"
exit $rc
