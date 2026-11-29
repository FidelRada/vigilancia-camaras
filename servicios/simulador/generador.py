"""T1.3: generador de escenarios con semilla fija y verdad de terreno (ESC-01 a ESC-34 de 04_plan_de_pruebas).

Cada escenario es un JSON con `esperado` (incidencias, accesos, suprimidos). Mismo `--semilla`, mismos bytes.
Los tiempos `t` son segundos desde el primer evento; `hora_local` es la hora local (America/La_Paz) del primero.
Los escenarios 16-22 (accesos) llevan `fase: 4`: se generan pero el conector de la Fase 1 no los evalua.
Uso: python3 generador.py [--semilla 42] [--salida escenarios]
"""
import argparse
import json
import os
import random
import zlib

BASE = ("ESC-02", "ESC-05", "ESC-09", "ESC-23", "ESC-27")   # los 5 escenarios base de T1.3


def _p(semilla, clave):
    return random.Random(semilla * 1000003 + zlib.crc32(clave.encode()))


def objeto(semilla, oid, label, zona, ini, fin, paso, camara="cam1", quieto_desde=None, foto_desde=0.0,
           clip=True, entrada=None, zonas_ini=None, cuadros=None):
    """Genera new, updates cada `paso` s y end de un objeto que esta en `zona` de ini a fin."""
    r = _p(semilla, oid)
    ev = []
    t = ini
    zonas = [zona] if zona else []
    while True:
        tipo = "new" if not ev else ("end" if t >= fin else "update")
        ev.append({
            "t": round(t, 3), "type": tipo, "id": oid, "camara": camara, "label": label,
            "zonas": zonas, "entradas": zonas if tipo == "new" else [],
            "top_score": round(0.6 + r.random() * 0.35, 3),
            "stationary": quieto_desde is not None and (t - ini) >= quieto_desde,
            "has_snapshot": (t - ini) >= foto_desde, "has_clip": clip, "false_positive": False,
        })
        if cuadros is not None:
            ev[-1]["cuadros"] = cuadros
        if tipo == "end":
            return ev
        t = min(t + paso, fin)


def esc(id_, descr, hora, esperado, eventos, fase=1, **extra):
    d = {"id": id_, "descripcion": descr, "hora_local": hora, "camara": "cam1", "fase": fase,
         "esperado": esperado, "eventos": sorted(eventos, key=lambda e: e["t"])}
    d.update(extra)
    return d


def genera(semilla):
    S = semilla
    E = {}
    inc = lambda n, regla=None, sup=0: {"incidencias": n, "accesos": 0, "suprimidos": sup, **({"regla": regla} if regla else {})}  # noqa: E731
    nada = inc(0)
    # ---- Norma 1: persona fuera de horario (franja permitida 08:00-20:00) ----
    E["ESC-01"] = esc("ESC-01", "Persona en zona con horario, 14:00 local, 10 s", "14:00:00", nada,
                      objeto(S, "p1", "person", "piscina", 0, 10, 2))
    E["ESC-02"] = esc("ESC-02", "Persona en la misma zona, 23:00 local, 6 s", "23:00:00", inc(1, "N1_FUERA_HORARIO"),
                      objeto(S, "p1", "person", "piscina", 0, 6, 2))
    E["ESC-03"] = esc("ESC-03", "Persona 23:00 local, 4 s (menor que 5 s)", "23:00:00", nada,
                      objeto(S, "p1", "person", "piscina", 0, 4, 2))
    E["ESC-04"] = esc("ESC-04", "Persona entra a las 19:59:58 y sigue presente al cierre: incidencia 5 s despues de las 20:00:00",
                      "19:59:58", {**inc(1, "N1_FUERA_HORARIO"), "aviso_local": "20:00:05"},
                      objeto(S, "p1", "person", "piscina", 0, 14, 2))
    # ---- Norma 2: mascotas ----
    E["ESC-05"] = esc("ESC-05", "Perro 3 s en zona sin mascotas, 14:00", "14:00:00", inc(1, "N2_MASCOTAS"),
                      objeto(S, "d1", "dog", "jardin_sin_mascotas", 0, 3, 1))
    E["ESC-06"] = esc("ESC-06", "Perro 2 s", "14:00:00", nada, objeto(S, "d1", "dog", "jardin_sin_mascotas", 0, 2, 1))
    E["ESC-07"] = esc("ESC-07", "Gato 4 s a las 03:00", "03:00:00", inc(1, "N2_MASCOTAS"),
                      objeto(S, "c1", "cat", "jardin_sin_mascotas", 0, 4, 1))
    E["ESC-08"] = esc("ESC-08", "Perro con una persona al lado (correa no modelada)", "14:00:00", inc(1, "N2_MASCOTAS"),
                      objeto(S, "d1", "dog", "jardin_sin_mascotas", 0, 6, 2) +
                      objeto(S, "p1", "person", "jardin_sin_mascotas", 0, 6, 2))
    # ---- Norma 3: vehiculo detenido (T = 5 min) ----
    E["ESC-09"] = esc("ESC-09", "Automovil detenido 6 min en zona de no estacionar, update periodico stationary", "10:00:00",
                      inc(1, "N3_ESTACIONAMIENTO"), objeto(S, "a1", "car", "no_estacionar", 0, 360, 30, quieto_desde=10))
    E["ESC-10"] = esc("ESC-10", "Automovil que cruza la zona en 90 s", "10:00:00", nada,
                      objeto(S, "a1", "car", "no_estacionar", 0, 90, 10))
    E["ESC-11"] = esc("ESC-11", "Automovil detenido 4 min 30 s y se va", "10:00:00", nada,
                      objeto(S, "a1", "car", "no_estacionar", 0, 270, 30, quieto_desde=10))
    E["ESC-12"] = esc("ESC-12", "Automovil quieto 12 min con 40 update", "10:00:00", inc(1, "N3_ESTACIONAMIENTO"),
                      objeto(S, "a1", "car", "no_estacionar", 0, 720, 18, quieto_desde=10))
    E["ESC-13"] = esc("ESC-13", "Automovil sale y vuelve a los 200 s (>120 s) y se queda 6 min: hecho nuevo (A12)", "10:00:00",
                      inc(2, "N3_ESTACIONAMIENTO"),
                      objeto(S, "a1", "car", "no_estacionar", 0, 360, 30, quieto_desde=10) +
                      objeto(S, "a2", "car", "no_estacionar", 560, 920, 30, quieto_desde=10))
    E["ESC-14"] = esc("ESC-14", "Automovil 4 min, sale y vuelve a los 60 s (<120 s) y completa 2 min mas: mismo hecho, 1 aviso (A12)",
                      "10:00:00", inc(1, "N3_ESTACIONAMIENTO"),
                      objeto(S, "a1", "car", "no_estacionar", 0, 240, 30, quieto_desde=10) +
                      objeto(S, "a2", "car", "no_estacionar", 300, 420, 30, quieto_desde=10))
    E["ESC-14B"] = esc("ESC-14B", "Automovil 6 min (avisado), sale y vuelve a los 60 s y se queda 6 min: sin re-aviso", "10:00:00",
                       inc(1, "N3_ESTACIONAMIENTO"),
                       objeto(S, "a1", "car", "no_estacionar", 0, 360, 30, quieto_desde=10) +
                       objeto(S, "a2", "car", "no_estacionar", 420, 780, 30, quieto_desde=10))
    E["ESC-15"] = esc("ESC-15", "Dos autos en zona donde se permite estacionar y uno en zona de no estacionar, 6 min", "10:00:00",
                      inc(1, "N3_ESTACIONAMIENTO"),
                      objeto(S, "a1", "car", "estacionamiento_permitido", 0, 360, 30, quieto_desde=10) +
                      objeto(S, "a2", "car", "estacionamiento_permitido", 0, 360, 30, quieto_desde=10) +
                      objeto(S, "a3", "car", "no_estacionar", 0, 360, 30, quieto_desde=10))
    # ---- Registro de accesos (Fase 4; se generan, no se evaluan en la Fase 1) ----
    cruce = lambda oid, label, z1, z2, t1, t2, fin: (  # noqa: E731
        objeto(S, oid + "a", label, z1, 0, t1, 1) + objeto(S, oid + "b", label, z2, t2, fin, 1))
    acc = lambda n, *sentidos: {"incidencias": 0, "accesos": n, "sentidos": sorted(sentidos)}  # noqa: E731
    E["ESC-16"] = esc("ESC-16", "Persona cruza exterior a interior en 4 s", "10:00:00", acc(1, "entrada"),
                      cruce("p1", "person", "acceso_exterior", "acceso_interior", 2, 3, 6), fase=4)
    E["ESC-17"] = esc("ESC-17", "Persona cruza interior a exterior en 4 s", "10:00:00", acc(1, "salida"),
                      cruce("p1", "person", "acceso_interior", "acceso_exterior", 2, 3, 6), fase=4)
    E["ESC-18"] = esc("ESC-18", "Automovil cruza en 6 s", "10:00:00", acc(1, "entrada"),
                      cruce("a1", "car", "acceso_exterior", "acceso_interior", 3, 5, 9), fase=4)
    E["ESC-19"] = esc("ESC-19", "Objeto toca solo la zona exterior y se va", "10:00:00", acc(0),
                      objeto(S, "p1", "person", "acceso_exterior", 0, 5, 1), fase=4)
    E["ESC-20"] = esc("ESC-20", "Objeto cruza con 11 s entre zonas", "10:00:00", acc(0),
                      cruce("p1", "person", "acceso_exterior", "acceso_interior", 2, 13, 16), fase=4)
    E["ESC-21"] = esc("ESC-21", "Persona entra a la zona interior, retrocede y vuelve al exterior", "10:00:00", acc(0),
                      objeto(S, "p1", "person", "acceso_exterior", 0, 3, 1) + objeto(S, "p1b", "person", "acceso_interior", 3, 5, 1) +
                      objeto(S, "p1c", "person", "acceso_exterior", 5, 8, 1), fase=4)
    E["ESC-22"] = esc("ESC-22", "Cruce simultaneo en sentidos opuestos (se mide; limite declarado)", "10:00:00", acc(2, "entrada", "salida"),
                      cruce("pa", "person", "acceso_exterior", "acceso_interior", 2, 3, 6) +
                      cruce("pb", "person", "acceso_interior", "acceso_exterior", 2, 3, 6), fase=4)
    # T4.4: dos escenarios de frontera mas (el plan fija ESC-16 a ESC-22; los ids de la Fase 4 siguen a ESC-32 sin reutilizar ninguno)
    ev33 = objeto(S, "p1", "person", "acceso_exterior", 0, 6, 1)           # un solo id que cambia de zona (como hace Frigate real)
    for e in ev33:
        if e["t"] >= 3:
            e["zonas"] = ["acceso_interior"]
            e["entradas"] = ["acceso_interior"] if e["t"] == 3 else []
    E["ESC-33"] = esc("ESC-33", "Un solo id pasa de la zona exterior a la interior (current_zones cambia en el mismo objeto)", "10:00:00",
                      acc(1, "entrada"), ev33, fase=4)
    # Fase 4, correccion O-1: ESC-22 solo pasaba por el empate exacto de tiempo. Variantes con desfase de 0,5 s entre los dos cruces.
    def un_id(oid, z1, z2, desfase):                # un solo id que cambia de zona (como Frigate real), arrancando `desfase` s despues
        ev = objeto(S, oid, "person", z1, 0, 6, 1)
        for e in ev:
            if e["t"] >= 3:
                e["zonas"] = [z2]
                e["entradas"] = [z2] if e["t"] == 3 else []
            e["t"] = round(e["t"] + desfase, 3)
        return ev
    E["ESC-22B"] = esc("ESC-22B", "Cruces opuestos con el mismo id por cruce y 0,5 s de desfase (lo que hace Frigate real)", "10:00:00",
                       acc(2, "entrada", "salida"), un_id("pa", "acceso_exterior", "acceso_interior", 0) +
                       un_id("pb", "acceso_interior", "acceso_exterior", 0.5), fase=4)
    E["ESC-22C"] = esc("ESC-22C", "Cruces opuestos con un id distinto por zona y 0,5 s de desfase (limite declarado: se pierden ambos)", "10:00:00",
                       acc(2, "entrada", "salida"), cruce("pa", "person", "acceso_exterior", "acceso_interior", 2, 3, 6) +
                       [dict(e, t=round(e["t"] + 0.5, 3)) for e in cruce("pb", "person", "acceso_interior", "acceso_exterior", 2, 3, 6)], fase=4)
    E["ESC-34"] = esc("ESC-34", "Reversa: entra y 30 s despues sale (dos cruces completos, ventanas separadas)", "10:00:00", acc(2, "entrada", "salida"),
                      cruce("pa", "person", "acceso_exterior", "acceso_interior", 2, 3, 6) +
                      [dict(e, t=e["t"] + 30) for e in cruce("pb", "person", "acceso_interior", "acceso_exterior", 2, 3, 6)], fase=4)
    # ---- Contrato, idempotencia, ciclo, antirrebote, foto, silencio, inercia ----
    dup = objeto(S, "p1", "person", "piscina", 0, 7, 2)
    E["ESC-23"] = esc("ESC-23", "Mismo mensaje `new` reenviado 3 veces", "23:00:00", inc(1, "N1_FUERA_HORARIO"),
                      dup + [dict(dup[0], t=0.01), dict(dup[0], t=0.02)])
    ev25 = objeto(S, "p1", "person", "piscina", 0, 7, 2)[:1]       # un solo mensaje: new sin `camera`
    ev25[0]["omitir"] = ["camera"]
    E["ESC-25"] = esc("ESC-25", "Mensaje al que le falta `camera`", "23:00:00", {**nada, "rechazados": 1}, ev25)
    E["ESC-26"] = esc("ESC-26", "Zona y etiqueta sin regla (automovil en la piscina)", "23:00:00", nada,
                      objeto(S, "a1", "car", "piscina", 0, 10, 2))
    E["ESC-27"] = esc("ESC-27", "Secuencia new, 5 update, end del mismo id: enriquecida y cerrada con fecha_fin", "23:00:00",
                      {**inc(1, "N1_FUERA_HORARIO"), "con_fin": True}, objeto(S, "p1", "person", "piscina", 0, 12, 2))
    E["ESC-28"] = esc("ESC-28", "Dos objetos distintos, misma zona y etiqueta, dentro de 120 s: 1 aviso y 1 suprimido", "23:00:00",
                      inc(1, "N1_FUERA_HORARIO", sup=1),
                      objeto(S, "pa", "person", "piscina", 0, 8, 2) + objeto(S, "pb", "person", "piscina", 3, 11, 2))
    E["ESC-29"] = esc("ESC-29", "Sin foto al disparar; la foto llega 4 s despues: incidencia con foto", "23:00:00",
                      {**inc(1, "N1_FUERA_HORARIO"), "foto": "con_foto"},
                      objeto(S, "p1", "person", "piscina", 0, 12, 2, foto_desde=9))
    E["ESC-29B"] = esc("ESC-29B", "Sin foto 10 s tras disparar: aviso sin foto y adjunto posterior (A6, H10)", "23:00:00",
                       {**inc(1, "N1_FUERA_HORARIO"), "foto": "sin_foto_luego_adjunto"},
                       objeto(S, "p1", "person", "piscina", 0, 22, 2, foto_desde=19))
    base30 = objeto(S, "a1", "car", "no_estacionar", 0, 5, 5, quieto_desde=0)   # new en 0 y end en 5
    ev30 = [base30[0], dict(base30[0], t=5.0, type="update", entradas=[], stationary=True),
            dict(base30[0], t=360.0, type="end", entradas=[], stationary=True)]
    E["ESC-30"] = esc("ESC-30", "Automovil quieto 6 min, sin mensajes tras el update inicial: 1 incidencia a los 5 min (reloj interno)",
                      "10:00:00", {**inc(1, "N3_ESTACIONAMIENTO"), "aviso_t": 300}, ev30)
    ev31 = objeto(S, "p1", "person", "piscina", 0, 0.4, 0.2, cuadros=2)
    E["ESC-31"] = esc("ESC-31", "Objeto que aparece solo 2 cuadros y desaparece (inercia de 3 cuadros emulada)", "23:00:00", nada, ev31,
                      inercia_cuadros=3)
    E["ESC-32"] = esc("ESC-32", "Motocicleta detenida 6 min en zona de no estacionar (fuera de la regla 3)", "10:00:00", nada,
                      objeto(S, "m1", "motorcycle", "no_estacionar", 0, 360, 30, quieto_desde=10))
    # ---- ESC-24: rafaga de 1000 mensajes: 250 objetos (camaras distintas) x (new, 2 update, end) ----
    ev = []
    for i in range(250):
        cam = "cam_b%03d" % i
        ev += objeto(S, "b%03d" % i, "person", "piscina", i * 0.2, i * 0.2 + 7, 2.5, camara=cam)
    E["ESC-24"] = esc("ESC-24", "Rafaga de 1000 mensajes (250 objetos x 4) con el stub apagado a mitad y reinicio del conector",
                      "23:00:00", {**inc(250, "N1_FUERA_HORARIO"), "mensajes": len(ev)}, ev)
    ev = []
    for i in range(50):
        ev += objeto(S, "r%03d" % i, "person", "piscina", i * 0.2, i * 0.2 + 7, 2.5, camara="cam_r%03d" % i)
    E["ESC-24R"] = esc("ESC-24R", "ESC-24 reducido: 50 objetos x 4 mensajes (PT-RF-19)", "23:00:00",
                       {**inc(50, "N1_FUERA_HORARIO"), "mensajes": len(ev)}, ev)
    return E


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--semilla", type=int, default=42)
    ap.add_argument("--salida", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "escenarios"))
    a = ap.parse_args()
    os.makedirs(a.salida, exist_ok=True)
    for k, v in genera(a.semilla).items():
        v["semilla"] = a.semilla
        v["base"] = k in BASE
        with open(os.path.join(a.salida, k + ".json"), "w", encoding="utf-8") as f:
            json.dump(v, f, indent=1, sort_keys=True, ensure_ascii=False)
            f.write("\n")


if __name__ == "__main__":
    main()
