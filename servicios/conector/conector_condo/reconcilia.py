"""T1.16: reconciliacion contra la API de eventos del simulador/Frigate y vigilancia de `frigate/available`.

Al arrancar, tras reconectar al broker y cada N minutos: lista los eventos con `after` = (ultimo start_time conciliado - margen)
y crea los que el conector no vio (sin duplicar los ya procesados) o cierra los que perdieron su `end`. Lo que Frigate no
publico ni guardo queda fuera (limite declarado).
"""
import json
import time
import urllib.request

from . import contrato
from .ingesta import registra

MARGEN_S = 300


def _msg(e, tipo, t):
    zonas = list(e.get("zones", []))
    return {"type": tipo, "before": {}, "after": {
        "id": e["id"], "camera": e["camera"], "label": e["label"], "top_score": float(e.get("top_score") or (e.get("data") or {}).get("top_score") or 0),
        "start_time": e["start_time"], "end_time": e.get("end_time") if tipo == "end" else None, "frame_time": t,
        "current_zones": zonas, "entered_zones": zonas if tipo == "new" else [], "has_snapshot": bool(e.get("has_snapshot")),
        "has_clip": bool(e.get("has_clip")), "stationary": False, "false_positive": bool(e.get("false_positive"))}}


def reconcilia(db, motor, frigate_url):
    """Devuelve (eventos_listados, creados, cerrados). Lanza si la API no responde."""
    desde = db.meta("conciliado_hasta")
    after = 0 if desde is None else max(0, desde - MARGEN_S)
    with urllib.request.urlopen("%s/api/events?after=%s&limit=5000" % (frigate_url.rstrip("/"), after), timeout=15) as x:
        eventos = json.loads(x.read())
    creados = cerrados = 0
    for e in sorted(eventos, key=lambda e: e["start_time"]):
        if e["label"] not in motor.etiquetas:
            continue
        try:                      # un evento de la API tambien debe cumplir el contrato minimo (RF-18)
            contrato.valida(json.dumps(_msg(e, "end" if e.get("end_time") else "new", e.get("end_time") or e["start_time"])))
        except (contrato.Rechazo, KeyError, TypeError) as ex:
            db.rechaza("api_" + (getattr(ex, "motivo", None) or repr(ex)[:40]), "api/events", json.dumps(e)[:500])
            continue
        with motor.cerrojo:
            obj = db.objeto(e["id"])
            visto = db.con.execute("SELECT 1 FROM procesados WHERE id=?", (e["id"],)).fetchone()
            if obj is None and not visto:
                motor.mensaje(_msg(e, "new", e["start_time"]), e["start_time"], (None, None, time.time()))
                creados += 1
                if e.get("end_time"):
                    motor.mensaje(_msg(e, "end", e["end_time"]), e["end_time"], (None, None, time.time()))
            elif obj is not None and e.get("end_time"):
                motor.mensaje(_msg(e, "end", e["end_time"]), e["end_time"], (None, None, time.time()))
                cerrados += 1
    if eventos:
        db.pon_meta("conciliado_hasta", max(max(e["start_time"] for e in eventos), desde or 0))
    db.contar("reconciliados", creados)
    db.contar("reconciliados_cierre", cerrados)
    registra("reconciliacion", listados=len(eventos), creados=creados, cerrados=cerrados, after=after)
    return len(eventos), creados, cerrados
