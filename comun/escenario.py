"""Construye los mensajes `frigate/events` de un escenario (usado por el simulador y por las pruebas con reloj virtual)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import huso  # noqa: E402


def mensajes(esc, fecha, prefijo):
    """Devuelve [(t, mensaje)] ordenado por t. `omitir` quita campos de `after` (escenarios de contrato).
    La inercia de 3 cuadros emulada: un objeto con menos cuadros que la inercia no publica entrada a zona."""
    base = huso.local_a_epoch(fecha, esc["hora_local"])
    inicio, previo, out = {}, {}, []
    inercia = esc.get("inercia_cuadros", 3)
    for ev in esc["eventos"]:
        oid = ev["id"]
        inicio.setdefault(oid, ev["t"])
        t_ini = base + inicio[oid]
        eid = "%d.%03d-%s%s" % (int(t_ini), int(t_ini % 1 * 1000), prefijo, oid)
        zonas = [] if (ev.get("cuadros") is not None and ev["cuadros"] < inercia) else list(ev["zonas"])
        after = {
            "id": eid, "camera": ev["camara"], "label": ev["label"], "top_score": ev["top_score"],
            "start_time": t_ini, "end_time": base + ev["t"] if ev["type"] == "end" else None, "frame_time": base + ev["t"],
            "current_zones": zonas, "entered_zones": [z for z in ev.get("entradas", []) if z in zonas],
            "has_snapshot": ev["has_snapshot"], "has_clip": ev["has_clip"], "stationary": ev["stationary"],
            "false_positive": ev["false_positive"],
        }
        if ev.get("sub_label") is not None:          # solo escenarios de prueba del perfil core (T4.3); el normal no lo lleva
            after["sub_label"] = ev["sub_label"]
        for campo in ev.get("omitir", []):
            after.pop(campo, None)
        out.append((ev["t"], {"type": ev["type"], "before": previo.get(oid, {}), "after": after}))
        previo[oid] = dict(after)
    return out
