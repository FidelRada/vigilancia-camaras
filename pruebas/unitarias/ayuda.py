"""Ayudas de las pruebas del motor con reloj virtual (sin contenedores)."""
import copy
import json
import os
import sys
import tempfile

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for d in ("servicios/conector", "comun"):
    sys.path.insert(0, os.path.join(RAIZ, d))
import escenario  # noqa: E402
import mini_yaml  # noqa: E402
from conector_condo import almacen, ingesta, motor, reloj  # noqa: E402


def cfg_base():
    with open(os.path.join(RAIZ, "servicios", "conector", "config", "reglas.yaml"), encoding="utf-8") as f:
        return mini_yaml.carga(f.read())


def escenarios():
    d = os.path.join(RAIZ, "servicios", "simulador", "escenarios")
    return {f[:-5]: json.load(open(os.path.join(d, f), encoding="utf-8")) for f in sorted(os.listdir(d))}


def nuevo(cfg=None):
    f = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    f.close()
    db = almacen.Almacen(f.name)
    rel = reloj.RelojVirtual()
    return db, motor.Motor(db, copy.deepcopy(cfg or cfg_base())), rel


def corre(esc, cfg=None, fecha="2031-05-01", cola_extra=0, db_motor=None, hasta=None, desde_t=None):
    """Reproduce un escenario con reloj virtual (pulso de 1 s). Devuelve dict con el resultado observable."""
    db, mot, rel = db_motor or nuevo(cfg)
    msgs = escenario.mensajes(esc, fecha, "x-")
    base = msgs[0][1]["after"]["frame_time"] - msgs[0][0]
    tmax = max(t for t, _ in msgs) + cola_extra
    avisos = []        # (t_virtual, clave) cuando aparece una creacion en la cola
    vistos = set()
    s = 0
    i = 0
    while s <= tmax:
        while i < len(msgs) and msgs[i][0] <= s:
            t, m = msgs[i]
            ingesta.ingiere(db, mot, rel, "frigate/events", json.dumps(m).encode())
            rel.t = base + t
            _anota(db, avisos, vistos, t)
            i += 1
        rel.t = base + s
        mot.tick(rel.t)
        _anota(db, avisos, vistos, s)
        s += 1
    filas = db.con.execute("SELECT * FROM cola ORDER BY seq").fetchall()
    cre = [r for r in filas if r["tipo"] == "creacion"]
    return {"db": db, "motor": mot, "base": base, "filas": filas, "creaciones": cre, "avisos": avisos,
            "suprimidos": db.contador("suprimidos"), "rechazados": db.contador("rechazados"),
            "tipos": [r["tipo"] for r in filas]}


def _anota(db, avisos, vistos, t):
    for r in db.con.execute("SELECT clave,tipo FROM cola WHERE tipo='creacion'"):
        if r["clave"] not in vistos:
            vistos.add(r["clave"])
            avisos.append((t, r["clave"]))
