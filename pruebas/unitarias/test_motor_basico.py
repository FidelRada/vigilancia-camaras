"""T1.6 (parte motor), T1.7, T1.8, T1.9, T1.10, T1.11, T1.12: reglas con reloj virtual."""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import ayuda  # noqa: E402

ESC = ayuda.escenarios()


def n(esc, **kw):
    return len(ayuda.corre(ESC[esc], **kw)["creaciones"])


class T18Persona(unittest.TestCase):
    def test_mismo_mensaje_14_y_23(self):
        a, b = n("ESC-01"), n("ESC-02")
        print("  T1.8 persona 10 s a las 14:00 -> %d incidencias; persona 6 s a las 23:00 -> %d" % (a, b))
        self.assertEqual((a, b), (0, 1))

    def test_4_s_no_y_5_s_si(self):
        e = copy.deepcopy(ESC["ESC-02"])
        quedan = []
        for dur in (4, 5):
            e2 = copy.deepcopy(ESC["ESC-02"])
            e2["eventos"] = [ev for ev in e2["eventos"] if ev["t"] < dur] + [dict(e2["eventos"][-1], t=float(dur))]
            quedan.append(len(ayuda.corre(e2)["creaciones"]))
        print("  T1.8 persona de 4 s -> %d; de 5 s -> %d" % tuple(quedan))
        self.assertEqual(quedan, [0, 1])

    def test_esc04_cierre_de_franja(self):
        r = ayuda.corre(ESC["ESC-04"])
        t, clave = r["avisos"][0]
        print("  T1.8 ESC-04: entra 19:59:58, aviso en t=%d s (20:00:%02d)" % (t, 58 + t - 60))
        self.assertEqual(t, 7)       # 19:59:58 + 7 s = 20:00:05

    def test_huso_mal_configurado_detectado(self):
        """PT-RF-05: con huso UTC el mismo mensaje de las 14:00 locales ya no cae dentro de la franja."""
        cfg = ayuda.cfg_base()
        cfg["huso"] = "UTC"
        a = n("ESC-01", cfg=cfg)   # 14:00 local = 18:00 UTC -> sigue dentro de 08-20; 23:00 local = 03:00 UTC -> fuera
        b = n("ESC-02", cfg=cfg)
        c = n("ESC-03", cfg=cfg)
        print("  PT-RF-05 huso UTC: ESC-01=%d ESC-02=%d ESC-03=%d" % (a, b, c))
        # ESC-02 (23:00 local = 03:00 UTC) sigue fuera de franja; el huso erroneo se detecta con 20:00-24:00 local
        e = copy.deepcopy(ESC["ESC-02"])
        e["hora_local"] = "17:00:00"           # 17:00 local = 21:00 UTC: con huso UTC es 'fuera', con America/La_Paz es 'dentro'
        ok_local = len(ayuda.corre(e)["creaciones"])
        mal = len(ayuda.corre(e, cfg=cfg)["creaciones"])
        print("  PT-RF-05 17:00 local: huso correcto -> %d; huso UTC mal configurado -> %d (la prueba lo detecta)" % (ok_local, mal))
        self.assertEqual((ok_local, mal), (0, 1))


class T19Mascotas(unittest.TestCase):
    def test_3_s_si_2_s_no_a_cualquier_hora(self):
        r = [n("ESC-05"), n("ESC-06"), n("ESC-07"), n("ESC-08")]
        print("  T1.9 perro 3 s=%d, perro 2 s=%d, gato 4 s a las 03:00=%d, perro con persona=%d" % tuple(r))
        self.assertEqual(r, [1, 0, 1, 1])

    def test_sin_campo_de_dueno_ni_correa(self):
        import json
        r = ayuda.corre(ESC["ESC-08"])
        vals = json.loads(r["creaciones"][0]["cuerpo"])
        print("  T1.9 campos de la incidencia:", sorted(vals))
        self.assertFalse({"dueno", "correa", "propietario"} & set(vals))


class T110Vehiculo(unittest.TestCase):
    def test_vehiculo(self):
        res = {k: n(k, cola_extra=2) for k in ("ESC-09", "ESC-10", "ESC-11", "ESC-12", "ESC-13", "ESC-14", "ESC-14B", "ESC-15")}
        print("  T1.10", res)
        self.assertEqual(res, {"ESC-09": 1, "ESC-10": 0, "ESC-11": 0, "ESC-12": 1, "ESC-13": 2, "ESC-14": 1, "ESC-14B": 1, "ESC-15": 1})

    def test_6_min_exactamente_una(self):
        r = ayuda.corre(ESC["ESC-09"])
        print("  T1.10 ESC-09: aviso en t=%d s (T = 300 s)" % r["avisos"][0][0])
        self.assertEqual(r["avisos"][0][0], 300)

    def test_t_configurable_3_y_10_min(self):
        for tmin, esperado in ((3, 1), (10, 0)):
            cfg = ayuda.cfg_base()
            for r in cfg["reglas"]:
                if r["codigo"] == "N3_ESTACIONAMIENTO":
                    r["t_min"] = tmin
            self.assertEqual(n("ESC-09", cfg=cfg), esperado)
        print("  T1.10 ESC-09 con T=3 min -> 1; con T=10 min -> 0")


class T111Antirrebote(unittest.TestCase):
    def test_cinco_update_un_aviso(self):
        e = copy.deepcopy(ESC["ESC-27"])
        r = ayuda.corre(e)
        print("  T1.11 new + 5 update + end del mismo objeto -> %d aviso (creacion) y %s" % (len(r["creaciones"]), r["tipos"]))
        self.assertEqual(len(r["creaciones"]), 1)

    def test_dos_objetos_un_aviso_un_suprimido(self):
        r = ayuda.corre(ESC["ESC-28"])
        print("  T1.11 ESC-28: %d aviso y %d suprimido contado" % (len(r["creaciones"]), r["suprimidos"]))
        self.assertEqual((len(r["creaciones"]), r["suprimidos"]), (1, 1))

    def test_pasada_la_ventana_avisa_de_nuevo(self):
        e = copy.deepcopy(ESC["ESC-28"])
        for ev in e["eventos"]:
            if ev["id"] == "pb":
                ev["t"] += 200
        r = ayuda.corre(e)
        print("  T1.11 segundo objeto 200 s despues (fuera de 120 s): %d avisos, %d suprimidos" % (len(r["creaciones"]), r["suprimidos"]))
        self.assertEqual((len(r["creaciones"]), r["suprimidos"]), (2, 0))

    def test_foto(self):
        import json
        a = ayuda.corre(ESC["ESC-29"], cola_extra=3)
        b = ayuda.corre(ESC["ESC-29B"], cola_extra=3)
        fa = json.loads(a["creaciones"][0]["cuerpo"])["tiene_foto"]
        fb = json.loads(b["creaciones"][0]["cuerpo"])["tiene_foto"]
        print("  T1.11 ESC-29: tiene_foto=%s (aviso en t=%s); ESC-29B: tiene_foto=%s (aviso en t=%s), items=%s" % (
            fa, a["avisos"][0][0], fb, b["avisos"][0][0], b["tipos"]))
        self.assertTrue(fa)
        self.assertFalse(fb)
        self.assertEqual(b["avisos"][0][0] - 5, 10)                # 10 s de espera tras cumplir la regla
        self.assertIn("adjunto", b["tipos"])


class T112Parametros(unittest.TestCase):
    def test_permanencia_3_a_10(self):
        a = n("ESC-05")
        cfg = ayuda.cfg_base()
        for r in cfg["reglas"]:
            if r["codigo"] == "N2_MASCOTAS":
                r["permanencia_s"] = 10
        b = n("ESC-05", cfg=cfg)
        e5 = copy.deepcopy(ESC["ESC-05"])
        e5["eventos"] = e5["eventos"][:-1] + [dict(e5["eventos"][-1], t=11.0)]
        c = n("ESC-05", cfg=cfg) if False else len(ayuda.corre(e5, cfg=cfg)["creaciones"])
        print("  T1.12/PT-RF-08: permanencia 3 s -> %d; 10 s -> %d (perro de 3 s); 10 s con perro de 11 s -> %d" % (a, b, c))
        self.assertEqual((a, b, c), (1, 0, 1))

    def test_valores_del_anexo_a(self):
        cfg = ayuda.cfg_base()
        rg = {r["codigo"]: r for r in cfg["reglas"]}
        print("  PT-RNF-12 valores:", {k: (v.get("permanencia_s"), v.get("t_min"), v.get("inercia")) for k, v in rg.items()},
              "antirrebote_s=%s espera_foto_s=%s" % (cfg["antirrebote_s"], cfg["espera_foto_s"]))
        self.assertEqual((rg["N1_FUERA_HORARIO"]["permanencia_s"], rg["N1_FUERA_HORARIO"]["inercia"]), (5, 3))
        self.assertEqual((rg["N2_MASCOTAS"]["permanencia_s"], rg["N2_MASCOTAS"]["inercia"]), (3, 3))
        self.assertEqual(rg["N3_ESTACIONAMIENTO"]["t_min"], 5)
        self.assertEqual((cfg["antirrebote_s"], cfg["espera_foto_s"]), (120, 10))


class TTardio(unittest.TestCase):
    def test_objeto_visto_a_mitad_de_vida(self):
        """T1.18: el `new` se perdio (QoS 0) y el primer mensaje visto es un update: la permanencia cuenta desde start_time."""
        import json
        import escenario
        from conector_condo import ingesta
        db, mot, rel = ayuda.nuevo()
        msgs = escenario.mensajes(ESC["ESC-02"], "2031-05-01", "x-")[1:]      # sin el `new`; start_time sigue siendo el del new
        for t, m in msgs:
            ingesta.ingiere(db, mot, rel, "frigate/events", json.dumps(m).encode())
            mot.tick(rel.t)
        n = len(db.con.execute("SELECT 1 FROM cola WHERE tipo='creacion'").fetchall())
        print("  T1.18 objeto visto desde el update (sin new): %d incidencia" % n)
        self.assertEqual(n, 1)


if __name__ == "__main__":
    unittest.main(verbosity=1)
