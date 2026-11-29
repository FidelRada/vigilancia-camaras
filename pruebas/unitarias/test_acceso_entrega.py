"""T4.3: el conector envia el registro con `condo.registro_acceso.recibir_acceso` (camara, fecha, hora, sentido y «desconocido»), con
`sub_label` solo si el perfil core lo habilita, idempotencia propia y un cruce = exactamente un registro y ninguna incidencia."""
import copy
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import ayuda  # noqa: E402

ESC = ayuda.escenarios()
CLAVES = {"camara", "fecha_hora", "sentido", "desconocido", "clave_idempotencia"}


def accesos(esc, cfg=None, extra=15):
    r = ayuda.corre(esc, cfg=cfg, cola_extra=extra)
    return [f for f in r["filas"] if f["tipo"] == "acceso"], r


class T43Entrega(unittest.TestCase):
    def test_un_cruce_un_registro_con_los_campos_justos_y_ninguna_incidencia(self):
        filas, r = accesos(ESC["ESC-16"])
        print("  T4.3 ESC-16: %d fila(s) de acceso; tipos en cola: %s" % (len(filas), r["tipos"]))
        self.assertEqual(r["tipos"], ["acceso"])             # ni una creacion de incidencia, ni adjunto, ni cierre
        f = filas[0]
        self.assertEqual((f["modelo"], f["metodo"]), ("condo.registro_acceso", "recibir_acceso"))
        v = json.loads(f["cuerpo"])
        print("  T4.3 cuerpo enviado:", json.dumps(v, sort_keys=True))
        self.assertEqual(set(v), CLAVES)
        self.assertEqual((v["camara"], v["sentido"], v["desconocido"]), ("cam1", "entrada", True))
        self.assertRegex(v["fecha_hora"], r"^2031-05-01T10:00:03-04:00$")       # fecha y hora local del instante en que aparecio en el destino
        self.assertEqual(f["clave"], v["clave_idempotencia"])
        self.assertIsNone(f["foto_de"])                       # nunca se adjunta foto a un acceso

    def test_salida_y_automovil(self):
        v = json.loads(accesos(ESC["ESC-17"])[0][0]["cuerpo"])
        self.assertEqual(v["sentido"], "salida")
        v = json.loads(accesos(ESC["ESC-18"])[0][0]["cuerpo"])
        self.assertEqual(v["sentido"], "entrada")

    def test_ninguna_incidencia_ni_campo_de_placa_en_ningun_escenario_de_acceso(self):
        for k in ("ESC-16", "ESC-17", "ESC-18", "ESC-19", "ESC-20", "ESC-21", "ESC-22", "ESC-22B", "ESC-33", "ESC-34"):
            filas, r = accesos(ESC[k])
            self.assertEqual(len(filas), ESC[k]["esperado"]["accesos"], k)
            self.assertEqual([t for t in r["tipos"] if t != "acceso"], [], "%s creo algo que no es un acceso" % k)
            for f in filas:
                self.assertEqual(set(json.loads(f["cuerpo"])), CLAVES)
        print("  T4.3 ESC-16..22, 33 y 34: solo filas de acceso, cada una con exactamente %s" % sorted(CLAVES))

    def test_sub_label_solo_con_el_perfil_core(self):
        e = copy.deepcopy(ESC["ESC-16"])
        for ev in e["eventos"]:
            if ev["id"] == "p1b":
                ev["sub_label"] = "Residente Sintetico"
        v = json.loads(accesos(e)[0][0]["cuerpo"])
        self.assertNotIn("sub_label", v)                       # operacion normal: vacio
        self.assertTrue(v["desconocido"])
        cfg = ayuda.cfg_base()
        cfg["accesos"]["sub_label"] = True                     # perfil core (config/prueba.yaml)
        cfg["_prueba"] = True                                  # lo que pone config.carga cuando existe prueba.yaml (R-1)
        v = json.loads(accesos(e, cfg=cfg)[0][0]["cuerpo"])
        self.assertEqual((v["sub_label"], v["desconocido"]), ("Residente Sintetico", False))
        print("  T4.3 sub_label: ausente por defecto; con accesos.sub_label=true viaja y desconocido=false")
        e2 = copy.deepcopy(ESC["ESC-16"])                      # con el perfil core pero sin sub_label en el mensaje: sigue «desconocido»
        v = json.loads(accesos(e2, cfg=cfg)[0][0]["cuerpo"])
        self.assertNotIn("sub_label", v)
        self.assertTrue(v["desconocido"])

    def test_idempotencia_propia_la_misma_clave_no_se_encola_dos_veces(self):
        filas, r = accesos(ESC["ESC-16"])
        mot, db = r["motor"], r["db"]
        reg = {"clave": filas[0]["clave"], "camara": "cam1", "t": 1.0, "sentido": "entrada", "sub_label": None}
        with db.tx():
            mot._emite_acceso(reg)
            mot._emite_acceso(reg)
        self.assertEqual(db.con.execute("SELECT COUNT(*) c FROM cola WHERE tipo='acceso'").fetchone()["c"], 1)
        self.assertEqual(db.contador("accesos_repetidos"), 2)
        print("  T4.3 idempotencia: la clave ya anotada no se vuelve a encolar (accesos_repetidos=2)")

    def test_un_reinicio_a_mitad_no_pierde_ni_duplica(self):
        """El estado de la cadena esta en SQLite: un motor nuevo sobre el mismo almacen emite el cruce una sola vez."""
        from conector_condo import motor
        db, mot, rel = ayuda.nuevo()
        r1 = ayuda.corre(ESC["ESC-16"], db_motor=(db, mot, rel), cola_extra=0)         # hasta el fin del escenario, sin esperar la ventana
        self.assertEqual([f for f in r1["filas"] if f["tipo"] == "acceso"], [])
        m2 = motor.Motor(db, copy.deepcopy(ayuda.cfg_base()))                          # el conector se reinicio
        for t in (13, 14, 20):
            m2.tick(r1["base"] + t)
        self.assertEqual(db.con.execute("SELECT COUNT(*) c FROM cola WHERE tipo='acceso'").fetchone()["c"], 1)
        print("  T4.3 reinicio a mitad del cruce: un motor nuevo sobre el mismo almacen emite 1 registro, no 0 ni 2")

    def test_o2_un_mismo_id_que_cruza_dos_veces_da_dos_filas_y_el_reenvio_no_duplica(self):
        """O-2 (revision de la Fase 4): la clave lleva el instante del cruce; el reenvio de un mismo cruce sigue siendo idempotente."""
        e = copy.deepcopy(ESC["ESC-33"])
        base = e["eventos"][0]
        ev = []
        for t in range(0, 41):                         # exterior 0-2, interior 3-19, exterior 20-24, interior 25-40, un mensaje por segundo
            z = "acceso_exterior" if (t < 3 or 20 <= t < 25) else "acceso_interior"
            ant = ev[-1]["zonas"] if ev else []
            ev.append(dict(base, t=float(t), type="new" if t == 0 else ("end" if t == 40 else "update"), zonas=[z],
                           entradas=[z] if z not in ant else []))
        e["eventos"] = ev
        filas, _ = accesos(e, extra=15)
        self.assertEqual([json.loads(f["cuerpo"])["sentido"] for f in filas], ["entrada", "entrada"])
        self.assertEqual(len({f["clave"] for f in filas}), 2)
        dup = copy.deepcopy(e)
        dup["eventos"] = sorted(ev + [dict(x, t=x["t"] + 0.01) for x in ev], key=lambda x: x["t"])      # cada mensaje reentregado
        filas2, _ = accesos(dup, extra=15)
        self.assertEqual(sorted(f["clave"] for f in filas2), sorted(f["clave"] for f in filas))
        print("  T4C O-2 conector: mismo id cruza dos veces = 2 filas con claves distintas; reenvio de cada mensaje = las mismas 2")


if __name__ == "__main__":
    unittest.main(verbosity=2)
