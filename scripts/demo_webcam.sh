#!/usr/bin/env bash
# DEMO con la webcam del autor como segunda camara (cam2) de Frigate real. No forma parte de la evaluacion.
# Uso: scripts/demo_webcam.sh iniciar | parar | estado
#   iniciar: enciende las camaras con compose.demo_webcam.yaml, activa la regla de demostracion (prueba.yaml)
#            y abre un puente local a la pantalla de Frigate en http://127.0.0.1:35000 (solo esta computadora; Frigate sigue sin publicarse)
#   parar:   quita la regla de demostracion, cierra el puente y apaga la pila (sin -v: los datos se conservan)
# Imagenes reales del autor: se conservan hasta 3 dias en Frigate y segun los plazos de Odoo; nunca entran a git (LIMITES.md).
# El cerrojo flock (.pila.lock) lo toma perfil.sh; este script NO lo toma antes (se bloquearia a si mismo).
set -eu
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"; cd "$RAIZ"
DEV=/dev/video0
PUENTE=condo_cam_puente_frigate_tmp
SOCAT='alpine/socat@sha256:5aa280c6fc5bee94dbd2bbdf2a58d30f50396eaa110be84b03636945b157ae68'
PRUEBA=servicios/conector/config/prueba.yaml
PLANTILLA=servicios/conector/config/prueba.demo_webcam.yaml
export COMPOSE_EXTRA=compose.demo_webcam.yaml

abre_puente() {
  docker rm -f "$PUENTE" >/dev/null 2>&1 || true
  # La red core es interna: un contenedor solo en ella no puede publicar puertos. Por eso el puente nace en la red por defecto
  # (publica 127.0.0.1:35000, solo esta computadora) y luego se conecta a core para llegar a frigate:5000.
  docker run -d --rm --name "$PUENTE" -p 127.0.0.1:35000:5000 "$SOCAT" TCP-LISTEN:5000,fork,reuseaddr TCP:frigate:5000 >/dev/null
  docker network connect condo_cam_core "$PUENTE"
}

case "${1:-}" in
  iniciar)
    [ -e "$DEV" ] || { echo "ERROR: no existe $DEV (no hay webcam)" >&2; exit 1; }
    if command -v fuser >/dev/null && fuser "$DEV" >/dev/null 2>&1; then
      echo "ERROR: otra aplicacion esta usando la webcam ($DEV). Cierrela (navegador, Meet, Zoom...) y repita." >&2; exit 1
    fi
    /usr/bin/cp -f "$PLANTILLA" "$PRUEBA"
    echo ">> Encendiendo las camaras con Frigate real y la webcam como cam2 (1 a 2 minutos)..."
    ORIGEN=frigate_real scripts/perfil.sh camaras
    abre_puente
    echo
    echo "Listo."
    echo "  Frigate (video en vivo y detecciones): http://127.0.0.1:35000   -> Live -> cam2   (puente temporal, solo local)"
    echo "  Odoo (en la oficina):                  https://127.0.0.1:\${PUERTO_OFICINA:-38443} (modo simulado) o https://IP_OFICINA:PUERTO (lan)"
    echo "     revisor01  -> Condominio > Incidencias > Cola de revision (incidencias de cam2 con su foto)"
    echo "     consulta01 -> Condominio > Accesos > Conteo por camara (entradas y salidas de cam2)"
    echo "  Demos: cruce frente a la camara de IZQUIERDA a DERECHA = entrada (al reves = salida);"
    echo "         quedese de pie en el CENTRO mas de 5 s = incidencia con su foto."
    echo "  No confirme las incidencias de cam2: confirmadas, su evidencia se conserva 90 dias."
    echo "  Para terminar: scripts/demo_webcam.sh parar"
    ;;
  parar)
    rm -f "$PRUEBA"
    docker rm -f "$PUENTE" >/dev/null 2>&1 || true
    scripts/perfil.sh pipeline
    echo "Demo detenida: regla de demostracion quitada, puente cerrado y camaras apagadas (datos conservados)."
    ;;
  estado)
    docker ps --format '{{.Names}}\t{{.Status}}' | grep -E "condo_cam_" || echo "nada encendido"
    [ -f "$PRUEBA" ] && echo "regla de demostracion: ACTIVA ($PRUEBA)" || echo "regla de demostracion: no"
    ;;
  *) echo "Uso: $0 iniciar|parar|estado" >&2; exit 2;;
esac
