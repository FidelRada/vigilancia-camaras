"""T6.2 y T6.3: medidas de las tres reglas y de los accesos sobre el SIMULADOR (linea base sintetica).

Que mide: reproduce cada escenario del generador (T1.3) con el motor REAL del conector y reloj virtual (sin broker ni Odoo) y compara
lo que el sistema creo (incidencias y registros de acceso) con la verdad de terreno de `verdad_terreno.json` (escrita a mano; sin
anotacion humana ni video real). Tolerancia temporal de A13: +-5 s.
  T6.2: VP, FP, FN, precision, exhaustividad, FP por hora y por camara, matriz de confusion por regla y proporcion de confirmadas.
  T6.3: conteo y sentido de accesos; los cruces opuestos simultaneos (ESC-22, 22B, 22C) van APARTE y no entran en el agregado.
Definiciones:
  * Emparejamiento por escenario y camara: primero misma regla y |inicio - t_hecho| <= 5 s (mas cercano primero) = VP; despues, entre lo
    que sobra, misma camara y |dt| <= 5 s con OTRA regla = confusion (cuenta como FP de la regla predicha y FN de la regla real).
  * Exhaustividad = VP / hechos. Precision = VP / incidencias del sistema. Ambas con +-5 s.
  * Proporcion de confirmadas = incidencias del sistema emparejadas con un hecho de verdad de terreno (de cualquier regla) dentro de
    +-5 s / incidencias del sistema. «Confirmada» NO es una decision humana: es coincidencia con el generador.
  * Precision por conteo (sin tiempo) = suma por escenario y regla de min(hechos, incidencias) / incidencias.
  * Horas = suma, por camara, del lapso entre el primer y el ultimo evento de cada escenario (tiempo de escenario, no de operacion).
Uso: python3 reglas_accesos.py --autoprueba   (conjunto de resultado conocido; debe pasar ANTES de medir)
     python3 reglas_accesos.py --medir [--salida DIR]
Todo contra el simulador; no son cifras del sistema real ni de un condominio. Cifras de una laptop; no extrapolables; sin umbral."""
import argparse
import csv
import datetime
import json
import os
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.abspath(os.path.join(AQUI, "..", ".."))
TOL = 5.0
REGLAS = ["N1_FUERA_HORARIO", "N2_MASCOTAS", "N3_ESTACIONAMIENTO"]
NINGUNA = "ninguna"
ROTULO = "linea base sintetica; origen=simulador; de una laptop; no extrapolable al servidor del condominio; sin umbral; sin anotacion humana"


def a_epoch(iso):
    return datetime.datetime.fromisoformat(iso).timestamp()


# ------------------------------------------------------------------ nucleo (funciones puras, las prueba --autoprueba)
def empareja(hechos, obs, tol=TOL):
    """hechos: [{regla, camara, t}], obs: [{regla, camara, t}] (t absoluto, mismo origen). Devuelve (vp, confusiones, fn, fp):
    vp = [(h, o)], confusiones = [(h, o)] (otra regla), fn = [h], fp = [o]. Mas cercano primero; sin repetir."""
    libres_h, libres_o = list(range(len(hechos))), list(range(len(obs)))
    vp, conf = [], []
    for misma in (True, False):
        pares = sorted(((abs(hechos[i]["t"] - obs[j]["t"]), i, j) for i in libres_h for j in libres_o
                        if hechos[i]["camara"] == obs[j]["camara"] and abs(hechos[i]["t"] - obs[j]["t"]) <= tol
                        and (hechos[i]["regla"] == obs[j]["regla"]) == misma))
        for _, i, j in pares:
            if i in libres_h and j in libres_o:
                (vp if misma else conf).append((hechos[i], obs[j]))
                libres_h.remove(i)
                libres_o.remove(j)
    return vp, conf, [hechos[i] for i in libres_h], [obs[j] for j in libres_o]


def evalua_reglas(escenarios):
    """escenarios: [{id, hechos, obs, camaras: {camara: horas}}]. Devuelve dict con todas las medidas."""
    cel = {(a, b): 0 for a in REGLAS + [NINGUNA] for b in REGLAS + [NINGUNA]}
    cuenta = {r: {"vp": 0, "fp": 0, "fn": 0, "hechos": 0, "obs": 0} for r in REGLAS}
    por_cam = {}
    por_esc = []
    conteo_ok = 0
    horas = {}
    desv = []
    for e in escenarios:
        vp, conf, fn, fp = empareja(e["hechos"], e["obs"])
        for h, o in vp:
            cel[(h["regla"], o["regla"])] += 1
            cuenta[h["regla"]]["vp"] += 1
            desv.append(abs(h["t"] - o["t"]))
        for h, o in conf:
            cel[(h["regla"], o["regla"])] += 1
            cuenta[h["regla"]]["fn"] += 1
            cuenta[o["regla"]]["fp"] += 1
        for h in fn:
            cel[(h["regla"], NINGUNA)] += 1
            cuenta[h["regla"]]["fn"] += 1
        for o in fp:
            cel[(NINGUNA, o["regla"])] += 1
            cuenta[o["regla"]]["fp"] += 1
        for h in e["hechos"]:
            cuenta[h["regla"]]["hechos"] += 1
        for o in e["obs"]:
            cuenta[o["regla"]]["obs"] += 1
        for cam, hs in e["camaras"].items():
            horas[cam] = horas.get(cam, 0.0) + hs
        for _, o in conf:
            por_cam.setdefault(o["camara"], 0)
            por_cam[o["camara"]] += 1
        for o in fp:
            por_cam.setdefault(o["camara"], 0)
            por_cam[o["camara"]] += 1
        cnt = sum(min(sum(1 for h in e["hechos"] if h["regla"] == r), sum(1 for o in e["obs"] if o["regla"] == r)) for r in REGLAS)
        ok = (len(e["hechos"]) == len(e["obs"]) and cnt == len(e["hechos"]))
        conteo_ok += ok
        por_esc.append({"escenario": e["id"], "hechos": len(e["hechos"]), "incidencias": len(e["obs"]), "vp": len(vp), "confusion": len(conf),
                        "fn": len(fn) + len(conf), "fp": len(fp) + len(conf), "conteo_coincide": ok, "min_conteo": cnt})
    tot = {k: sum(c[k] for c in cuenta.values()) for k in ("vp", "fp", "fn", "hechos", "obs")}
    cnt_total = sum(p["min_conteo"] for p in por_esc)
    horas_tot = sum(horas.values())
    fp_total = tot["fp"]

    def div(a, b):
        return round(a / b, 4) if b else None
    return {
        "hechos": tot["hechos"], "incidencias_sistema": tot["obs"], "vp": tot["vp"], "fp": fp_total, "fn": tot["fn"],
        "precision": div(tot["vp"], tot["obs"]), "exhaustividad": div(tot["vp"], tot["hechos"]),
        "precision_por_conteo": div(cnt_total, tot["obs"]),
        "proporcion_confirmadas": div(tot["vp"] + sum(v for (a, b), v in cel.items() if a != b and a != NINGUNA and b != NINGUNA), tot["obs"]),
        "escenarios": len(escenarios), "escenarios_con_conteo_coincidente": conteo_ok,
        "horas_camara": round(horas_tot / 3600, 4), "fp_por_hora": div(fp_total, horas_tot / 3600) if horas_tot else None,
        "horas_por_camara": {c: round(h / 3600, 4) for c, h in horas.items()},
        "fp_por_camara": {c: por_cam.get(c, 0) for c in horas},
        "por_regla": {r: {**c, "precision": div(c["vp"], c["vp"] + c["fp"]), "exhaustividad": div(c["vp"], c["hechos"])} for r, c in cuenta.items()},
        "matriz": {"%s>%s" % k: v for k, v in cel.items()}, "desv_max_s": round(max(desv), 3) if desv else None, "por_escenario": por_esc,
    }


def evalua_accesos(escenarios):
    """escenarios: [{id, verdad: [{sentido,t}], obs: [{sentido,t}], aparte: bool}]. Devuelve conteo y sentido, agregado sin los `aparte`."""
    res = {"agregado": {}, "aparte": {}, "por_escenario": []}
    acum = {False: {"esc": 0, "esc_ok": 0, "verdad": {"entrada": 0, "salida": 0}, "obs": {"entrada": 0, "salida": 0}, "vp": 0, "fp": 0, "fn": 0},
            True: {"esc": 0, "esc_ok": 0, "verdad": {"entrada": 0, "salida": 0}, "obs": {"entrada": 0, "salida": 0}, "vp": 0, "fp": 0, "fn": 0}}
    for e in escenarios:
        a = acum[bool(e.get("aparte"))]
        vs = sorted(x["sentido"] for x in e["verdad"])
        os_ = sorted(x["sentido"] for x in e["obs"])
        v_t = [dict(regla=x["sentido"], camara="c", t=x["t"]) for x in e["verdad"]]
        o_t = [dict(regla=x["sentido"], camara="c", t=x["t"]) for x in e["obs"]]
        vp, conf, fn, fp = empareja(v_t, o_t)     # el sentido hace de «regla»: VP exige mismo sentido y +-5 s
        a["esc"] += 1
        a["esc_ok"] += vs == os_
        for x in vs:
            a["verdad"][x] += 1
        for x in os_:
            a["obs"][x] += 1
        a["vp"] += len(vp)
        a["fp"] += len(fp) + len(conf)
        a["fn"] += len(fn) + len(conf)
        res["por_escenario"].append({"escenario": e["id"], "aparte": bool(e.get("aparte")), "verdad": ",".join(vs) or "-",
                                     "observado": ",".join(os_) or "-", "coincide": vs == os_, "vp": len(vp), "fp": len(fp) + len(conf), "fn": len(fn) + len(conf)})
    for clave, k in (("aparte", True), ("agregado", False)):
        a = acum[k]
        nv, no = sum(a["verdad"].values()), sum(a["obs"].values())
        a["registros_verdad"], a["registros_observados"] = nv, no
        a["error_de_conteo"] = no - nv
        a["exactitud_por_escenario"] = round(a["esc_ok"] / a["esc"], 4) if a["esc"] else None
        res[clave] = a
    return res


# ------------------------------------------------------------------ autoprueba con resultado conocido
def autoprueba():
    """Conjunto sintetico minimo con resultado conocido a mano. Cualquier diferencia es un defecto del script."""
    def h(r, c, t):
        return {"regla": r, "camara": c, "t": t}
    n1, n2, n3 = REGLAS
    esc = [{"id": "X1", "camaras": {"cam1": 3600.0},
            "hechos": [h(n1, "cam1", 0), h(n2, "cam1", 100), h(n3, "cam1", 200), h(n1, "cam2", 0)],
            "obs": [h(n1, "cam1", 3), h(n2, "cam1", 108), h(n1, "cam1", 201), h(n2, "cam2", 50)]},
           {"id": "X2", "camaras": {"cam2": 3600.0}, "hechos": [], "obs": []},
           {"id": "X3", "camaras": {"cam1": 0.0}, "hechos": [h(n3, "cam1", 10)], "obs": [h(n3, "cam1", 15.0)]}]   # justo en el borde de 5 s: VP
    r = evalua_reglas(esc)
    esperado = {"hechos": 5, "incidencias_sistema": 5, "vp": 2, "fp": 3, "fn": 3, "precision": 0.4, "exhaustividad": 0.4,
                "proporcion_confirmadas": 0.6, "horas_camara": 2.0, "fp_por_hora": 1.5,
                "fp_por_camara": {"cam1": 2, "cam2": 1}}
    mal = [k for k, v in esperado.items() if r[k] != v]
    m = r["matriz"]
    esp_m = {"N1_FUERA_HORARIO>N1_FUERA_HORARIO": 1, "N3_ESTACIONAMIENTO>N3_ESTACIONAMIENTO": 1, "N3_ESTACIONAMIENTO>N1_FUERA_HORARIO": 1,
             "N2_MASCOTAS>ninguna": 1, "N1_FUERA_HORARIO>ninguna": 1, "ninguna>N2_MASCOTAS": 2}
    for k, v in m.items():
        if v != esp_m.get(k, 0):
            mal.append("matriz[%s]=%s esperado %s" % (k, v, esp_m.get(k, 0)))
    # precision por conteo: X1: N1 min(2,2)=2? hechos N1=2 (cam1,cam2), obs N1=2 -> 2; N2 min(1,2)=1; N3 min(1,0)=0 ; X3: 1 -> 4 de 5
    if r["precision_por_conteo"] != 0.8:
        mal.append("precision_por_conteo=%s esperado 0.8" % r["precision_por_conteo"])
    a = evalua_accesos([
        {"id": "A1", "verdad": [{"sentido": "entrada", "t": 3}], "obs": [{"sentido": "entrada", "t": 3}]},
        {"id": "A2", "verdad": [{"sentido": "salida", "t": 3}], "obs": [{"sentido": "entrada", "t": 3}]},       # sentido invertido: FP y FN
        {"id": "A3", "verdad": [{"sentido": "entrada", "t": 3}, {"sentido": "salida", "t": 3}], "obs": [], "aparte": True},   # opuestos: perdidos
        {"id": "A4", "verdad": [], "obs": [{"sentido": "salida", "t": 9}]}])                                        # acceso de mas
    ag = a["agregado"]
    for k, v in {"esc": 3, "esc_ok": 1, "registros_verdad": 2, "registros_observados": 3, "vp": 1, "fp": 2, "fn": 1, "error_de_conteo": 1}.items():
        if ag[k] != v:
            mal.append("accesos.agregado[%s]=%s esperado %s" % (k, ag[k], v))
    ap = a["aparte"]
    for k, v in {"esc": 1, "esc_ok": 0, "registros_verdad": 2, "registros_observados": 0, "vp": 0, "fn": 2}.items():
        if ap[k] != v:
            mal.append("accesos.aparte[%s]=%s esperado %s" % (k, ap[k], v))
    if ag["verdad"] != {"entrada": 1, "salida": 1} or ag["obs"] != {"entrada": 2, "salida": 1}:
        mal.append("sentidos agregado: %s / %s" % (ag["verdad"], ag["obs"]))
    return mal, r, a


# ------------------------------------------------------------------ medicion
def carga_verdad():
    with open(os.path.join(AQUI, "verdad_terreno.json"), encoding="utf-8") as f:
        return json.load(f)


def medir():
    sys.path.insert(0, os.path.join(RAIZ, "pruebas", "unitarias"))
    import ayuda  # noqa: E402
    ver = carga_verdad()
    esc = ayuda.escenarios()
    reglas, accesos, avisos = [], [], []
    for k, e in esc.items():
        if k in ("ESC-24", "ESC-24R"):
            hechos_rel = []
            vistos = {}
            for ev in e["eventos"]:
                if ev["id"] not in vistos:
                    vistos[ev["id"]] = ev["t"]
                    hechos_rel.append({"regla": e["esperado"]["regla"], "camara": ev["camara"], "t": ev["t"]})
        else:
            hechos_rel = [dict(x) for x in ver["hechos"].get(k, [])]
        sent_v = ver["accesos"].get(k, [])
        # consistencia de MI verdad con la del generador (si no, la verdad esta mal escrita, no el sistema)
        if len(hechos_rel) != e["esperado"]["incidencias"]:
            avisos.append("%s: la verdad tiene %d hechos y el generador espera %d" % (k, len(hechos_rel), e["esperado"]["incidencias"]))
        if sorted(x["sentido"] for x in sent_v) != sorted(e["esperado"].get("sentidos", [])):
            avisos.append("%s: sentidos de la verdad %s distintos de los del generador %s" % (k, sent_v, e["esperado"].get("sentidos")))
        r = ayuda.corre(e, cola_extra=15)
        base = r["base"]
        obs_r, obs_a = [], []
        for f in r["filas"]:
            cu = json.loads(f["cuerpo"])
            if f["tipo"] == "creacion":
                obs_r.append({"regla": cu["regla"], "camara": cu["camara"], "t": a_epoch(cu["inicio"]) - base})
            elif f["tipo"] == "acceso":
                obs_a.append({"sentido": cu["sentido"], "t": a_epoch(cu["fecha_hora"]) - base})
        cams = {}
        for ev in e["eventos"]:
            lo, hi = cams.get(ev["camara"], (ev["t"], ev["t"]))
            cams[ev["camara"]] = (min(lo, ev["t"]), max(hi, ev["t"]))
        reglas.append({"id": k, "hechos": hechos_rel, "obs": obs_r, "camaras": {c: hi - lo for c, (lo, hi) in cams.items()}})
        accesos.append({"id": k, "verdad": sent_v, "obs": obs_a, "aparte": k in ver["opuestos_simultaneos"]})
    return reglas, accesos, avisos, esc


def grupo(cam):
    return "cam_b* (250 camaras sinteticas de ESC-24)" if cam.startswith("cam_b") else ("cam_r* (50 camaras sinteticas de ESC-24R)" if cam.startswith("cam_r") else cam)


def escribe(salida, reglas, accesos, avisos, esc):
    os.makedirs(salida, exist_ok=True)
    R = evalua_reglas(reglas)
    A = evalua_accesos(accesos)
    sinr = [e for e in reglas if e["id"] not in ("ESC-24", "ESC-24R")]
    R_sin = evalua_reglas(sinr)       # sin las dos rafagas (1000 y 200 mensajes): son 300 hechos iguales y dominan los conteos
    # por grupo de camara
    gh, gf = {}, {}
    for c, h in R["horas_por_camara"].items():
        g = grupo(c)
        gh[g] = gh.get(g, 0) + h
        gf[g] = gf.get(g, 0) + R["fp_por_camara"][c]
    with open(os.path.join(salida, "reglas_por_escenario.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["escenario", "hechos", "incidencias_sistema", "vp", "confusion", "fp", "fn", "conteo_coincide", "origen"])
        for p in R["por_escenario"]:
            w.writerow([p["escenario"], p["hechos"], p["incidencias"], p["vp"], p["confusion"], p["fp"], p["fn"], p["conteo_coincide"], "simulador"])
    with open(os.path.join(salida, "reglas_por_regla.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["regla", "hechos", "incidencias_sistema", "vp", "fp", "fn", "precision", "exhaustividad", "origen"])
        for r, c in R["por_regla"].items():
            w.writerow([r, c["hechos"], c["obs"], c["vp"], c["fp"], c["fn"], c["precision"], c["exhaustividad"], "simulador"])
    with open(os.path.join(salida, "matriz_confusion_reglas.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["verdad\\sistema"] + REGLAS + [NINGUNA])
        for a in REGLAS + [NINGUNA]:
            w.writerow([a] + [R["matriz"]["%s>%s" % (a, b)] if not (a == NINGUNA and b == NINGUNA) else "n/a" for b in REGLAS + [NINGUNA]])
    with open(os.path.join(salida, "reglas_por_camara.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["camara", "horas_de_escenario", "fp", "fp_por_hora", "origen"])
        for g in gh:
            w.writerow([g, round(gh[g], 4), gf[g], round(gf[g] / gh[g], 4) if gh[g] else "", "simulador"])
    with open(os.path.join(salida, "accesos_por_escenario.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["escenario", "aparte_opuestos_simultaneos", "verdad", "observado", "coincide", "vp", "fp", "fn", "origen"])
        for p in A["por_escenario"]:
            w.writerow([p["escenario"], p["aparte"], p["verdad"], p["observado"], p["coincide"], p["vp"], p["fp"], p["fn"], "simulador"])
    resumen = {"rotulo": ROTULO, "tolerancia_s": TOL, "reglas": {k: v for k, v in R.items() if k not in ("por_escenario",)},
               "reglas_sin_rafagas": {k: v for k, v in R_sin.items() if k not in ("por_escenario", "horas_por_camara", "fp_por_camara")},
               "accesos": {k: v for k, v in A.items() if k != "por_escenario"}, "avisos_de_consistencia": avisos}
    resumen["reglas"].pop("horas_por_camara")
    resumen["reglas"].pop("fp_por_camara")
    with open(os.path.join(salida, "reglas_accesos_resumen.json"), "w", encoding="utf-8") as f:
        json.dump(resumen, f, indent=1, ensure_ascii=False)
    return R, R_sin, A, gh, gf


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--autoprueba", action="store_true")
    ap.add_argument("--medir", action="store_true")
    ap.add_argument("--salida", default=os.path.join(AQUI, "resultados"))
    a = ap.parse_args()
    if a.autoprueba or a.medir:
        mal, r, ac = autoprueba()
        print("AUTOPRUEBA (conjunto con resultado conocido): " + ("OK" if not mal else "FALLO: %s" % mal))
        if mal:
            return 1
    if a.medir:
        reglas, accesos, avisos, esc = medir()
        for v in avisos:
            print("AVISO DE CONSISTENCIA:", v)
        R, R_sin, A, gh, gf = escribe(a.salida, reglas, accesos, avisos, esc)
        print("== T6.2 Reglas (%s)" % ROTULO)
        for etiqueta, x in (("TODOS los escenarios", R), ("SIN las rafagas ESC-24 y ESC-24R", R_sin)):
            print("-- %s: escenarios=%d hechos=%d incidencias=%d VP=%d FP=%d FN=%d" % (etiqueta, x["escenarios"], x["hechos"], x["incidencias_sistema"], x["vp"], x["fp"], x["fn"]))
            print("   precision=%s exhaustividad=%s precision_por_conteo=%s confirmadas(+-5 s)=%s | conteo coincide en %d de %d escenarios" % (
                x["precision"], x["exhaustividad"], x["precision_por_conteo"], x["proporcion_confirmadas"], x["escenarios_con_conteo_coincidente"], x["escenarios"]))
            print("   horas-camara de escenario=%s FP/hora=%s desviacion maxima de tiempo en VP=%s s" % (x["horas_camara"], x["fp_por_hora"], x["desv_max_s"]))
        for r, c in R["por_regla"].items():
            print("   %-20s hechos=%d incidencias=%d VP=%d FP=%d FN=%d precision=%s exhaustividad=%s" % (r, c["hechos"], c["obs"], c["vp"], c["fp"], c["fn"], c["precision"], c["exhaustividad"]))
        print("   FP por camara:", {g: (round(gh[g], 3), gf[g]) for g in gh}, "(grupo: horas, FP)")
        print("   matriz de confusion (filas verdad, columnas sistema):")
        for k, v in R["matriz"].items():
            if v:
                print("     %s = %d" % (k, v))
        print("== T6.3 Accesos (%s)" % ROTULO)
        for etiqueta, x in (("agregado (sin opuestos simultaneos)", A["agregado"]), ("APARTE: cruces opuestos simultaneos", A["aparte"])):
            print("-- %s: escenarios=%d, con conteo y sentido exactos=%d, verdad=%s (%d), observados=%s (%d), VP=%d FP=%d FN=%d" % (
                etiqueta, x["esc"], x["esc_ok"], x["verdad"], x["registros_verdad"], x["obs"], x["registros_observados"], x["vp"], x["fp"], x["fn"]))
        sin = [p["escenario"] for p in A["por_escenario"] if p["verdad"] == "-" and p["observado"] == "-"]
        for p in A["por_escenario"]:
            if p["escenario"] in sin:
                continue
            print("   %-8s verdad=%-16s observado=%-16s %s%s" % (p["escenario"], p["verdad"], p["observado"], "OK" if p["coincide"] else "DIFIERE", " (aparte)" if p["aparte"] else ""))
        print("   %d escenarios sin accesos esperados ni observados (sin diferencia): %s" % (len(sin), ", ".join(sin)))
        print("   escenarios con diferencia de TIEMPO (VP=0 con conteo igual) en las reglas:", [p["escenario"] for p in R["por_escenario"] if p["conteo_coincide"] and p["hechos"] and p["vp"] < p["hechos"]])
    return 0


if __name__ == "__main__":
    sys.exit(main())
