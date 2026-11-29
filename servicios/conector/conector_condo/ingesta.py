"""Ingesta de un mensaje crudo de MQTT: valida el contrato (T1.1) y lo pasa al motor, o lo manda a `rechazados`."""
import json
import sys
import time

from . import contrato


def ingiere(db, motor, reloj, tema, crudo, log=None, t2=None):
    """Devuelve 'ok' o 'rechazado'. Una excepcion de base de datos se propaga (sin PUBACK, el broker reentrega)."""
    log = log or (lambda *a, **k: None)
    t2 = t2 or time.time()
    try:
        m = contrato.valida(crudo)
    except contrato.Rechazo as e:
        db.rechaza(e.motivo, tema, crudo.decode(errors="replace") if isinstance(crudo, bytes) else str(crudo))
        log("rechazado", motivo=e.motivo, tema=tema)
        return "rechazado"
    ahora = reloj.ancla(m["after"]["frame_time"])
    db.pon_meta("reloj", [ahora, time.time()])      # para recuperar la hora de la fuente tras un reinicio
    motor.mensaje(m, ahora, (m.get("_t0"), m.get("_t1"), t2))
    return "ok"


def registra(evento, **campos):
    """Registro estructurado (una linea JSON por evento). Nunca imprime cabeceras ni claves."""
    campos.update(evento=evento, ts=round(time.time(), 3))
    print(json.dumps(campos, ensure_ascii=False), file=sys.stdout, flush=True)
