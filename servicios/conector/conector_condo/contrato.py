"""T1.1: contrato del mensaje `frigate/events` (02_arquitectura 3.1). Validacion con motivo.

Un mensaje al que le falta un campo minimo (RF-18) va a `rechazados` con el motivo y no avanza.
`after.sub_label` es opcional (solo pruebas simuladas, RF-40).
"""
import json

TIPOS = ("new", "update", "end")
# campo -> (tipos admitidos, admite nulo)
CAMPOS_AFTER = {
    "id": ((str,), False),
    "camera": ((str,), False),
    "label": ((str,), False),
    "top_score": ((int, float), False),
    "start_time": ((int, float), False),
    "end_time": ((int, float), True),     # nulo hasta `end`
    "frame_time": ((int, float), False),
    "current_zones": ((list,), False),
    "entered_zones": ((list,), False),
    "has_snapshot": ((bool,), False),
    "has_clip": ((bool,), False),
    "stationary": ((bool,), False),
    "false_positive": ((bool,), False),
}


class Rechazo(Exception):
    def __init__(self, motivo):
        super().__init__(motivo)
        self.motivo = motivo


def valida(crudo):
    """Devuelve el mensaje (dict) si es valido; lanza Rechazo(motivo) si no."""
    try:
        m = json.loads(crudo)
    except (ValueError, UnicodeDecodeError):
        raise Rechazo("json_invalido")
    if not isinstance(m, dict):
        raise Rechazo("no_es_objeto")
    if m.get("type") not in TIPOS:
        raise Rechazo("type_invalido")
    after = m.get("after")
    if not isinstance(after, dict):
        raise Rechazo("falta_after")
    if "before" in m and not isinstance(m["before"], dict):
        raise Rechazo("before_invalido")
    for campo, (tipos, nulo) in CAMPOS_AFTER.items():
        if campo not in after:
            raise Rechazo("falta_after.%s" % campo)
        v = after[campo]
        if v is None:
            if not nulo:
                raise Rechazo("nulo_after.%s" % campo)
            continue
        if isinstance(v, bool) and bool not in tipos:   # bool es subclase de int
            raise Rechazo("tipo_after.%s" % campo)
        if not isinstance(v, tipos):
            raise Rechazo("tipo_after.%s" % campo)
    if not after["id"].strip() or not after["camera"].strip() or not after["label"].strip():
        raise Rechazo("vacio_after.id_camera_label")
    for z in after["current_zones"] + after["entered_zones"]:
        if not isinstance(z, str):
            raise Rechazo("tipo_after.zonas")
    if m["type"] == "end" and after["end_time"] is None:
        raise Rechazo("end_sin_end_time")
    if "sub_label" in after and after["sub_label"] is not None and not isinstance(after["sub_label"], (str, list)):
        raise Rechazo("tipo_after.sub_label")
    return m
