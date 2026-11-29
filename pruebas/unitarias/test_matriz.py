"""T1.17 y T1.22: matriz «ocurre / no ocurre» de los escenarios de la Fase 1 contra su verdad de terreno (reloj virtual)."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import ayuda  # noqa: E402
import huso  # noqa: E402

ESC = ayuda.escenarios()


def evalua(id_):
    e = ESC[id_]
    r = ayuda.corre(e, cola_extra=3)
    exp = e["esperado"]
    obtenido = {"incidencias": len(r["creaciones"]), "suprimidos": r["suprimidos"], "rechazados": r["rechazados"]}
    ok = obtenido["incidencias"] == exp["incidencias"]
    if "suprimidos" in exp and exp["suprimidos"]:
        ok = ok and obtenido["suprimidos"] == exp["suprimidos"]
    if "rechazados" in exp:
        ok = ok and obtenido["rechazados"] == exp["rechazados"]
    extra = ""
    if "regla" in exp and r["creaciones"]:
        ok = ok and all(json.loads(c["cuerpo"])["regla"] == exp["regla"] for c in r["creaciones"])
    if "aviso_local" in exp:
        t = r["avisos"][0][0]
        hora = huso.epoch_a_local(r["base"] + t).strftime("%H:%M:%S")
        ok = ok and hora == exp["aviso_local"]
        extra = " aviso a las %s" % hora
    if "aviso_t" in exp:
        ok = ok and r["avisos"][0][0] == exp["aviso_t"]
        extra = " aviso a los %s s" % r["avisos"][0][0]
    if exp.get("con_fin"):
        ok = ok and r["tipos"][-1] == "cierre" and json.loads(r["filas"][-1]["cuerpo"])["fin"] is not None
        extra = " cierre con fin=%s, items=%s" % (json.loads(r["filas"][-1]["cuerpo"])["fin"][:19], r["tipos"])
    if exp.get("foto") == "con_foto":
        ok = ok and json.loads(r["creaciones"][0]["cuerpo"])["tiene_foto"] is True
    if exp.get("foto") == "sin_foto_luego_adjunto":
        ok = ok and json.loads(r["creaciones"][0]["cuerpo"])["tiene_foto"] is False and "adjunto" in r["tipos"]
        extra = " items=%s" % r["tipos"]
    return ok, exp["incidencias"], obtenido, extra, e


class TestMatriz(unittest.TestCase):
    def test_matriz_fase1(self):
        ids = [k for k, e in ESC.items() if e["fase"] == 1]
        print("\n  %-8s %-9s %-9s %-4s %s" % ("escenario", "esperado", "obtenido", "ok", "descripcion"))
        malos, ocurre_bien, nada_bien = [], 0, 0
        for k in ids:
            ok, esp, obt, extra, e = evalua(k)
            print("  %-8s %-9s %-9s %-4s %s%s" % (k, esp, obt["incidencias"], "SI" if ok else "NO", e["descripcion"][:70], extra))
            if not ok:
                malos.append(k)
        print("  %d escenarios de la Fase 1; fallan: %s; los ESC-16 a ESC-22 (accesos) son de la Fase 4 y no se evaluan aqui" % (len(ids), malos or "ninguno"))
        print("  MATRIZ: %d/%d correctos (%.0f %%)" % (len(ids) - len(malos), len(ids), 100 * (len(ids) - len(malos)) / len(ids)))
        self.assertEqual(malos, [])
        self.assertGreaterEqual(len(ids), 20)

    def test_t122_inercia_y_etiquetas(self):
        a = evalua("ESC-31")
        b = evalua("ESC-32")
        import escenario
        msg = escenario.mensajes(ESC["ESC-31"], "2031-05-01", "x-")
        print("  T1.22 ESC-31: el simulador emula la inercia: current_zones de sus mensajes=%s -> incidencias=%d" % (
            [m["after"]["current_zones"] for _, m in msg], a[2]["incidencias"]))
        print("  T1.22 ESC-32 (motocicleta 6 min en no_estacionar): incidencias=%d (fuera de la regla 3, declarado)" % b[2]["incidencias"])
        self.assertTrue(a[0] and b[0])
        self.assertTrue(all(m["after"]["current_zones"] == [] for _, m in msg))


if __name__ == "__main__":
    unittest.main(verbosity=1)
