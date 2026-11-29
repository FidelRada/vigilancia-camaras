"""T1.7: estado por objeto en SQLite, reloj interno y recuperacion tras reiniciar (sin contenedores)."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import ayuda  # noqa: E402
from conector_condo import almacen, motor  # noqa: E402

ESC = ayuda.escenarios()


class TestEstado(unittest.TestCase):
    def test_objeto_quieto_sin_mensajes_se_evalua(self):
        """ESC-30: tras el update inicial no llega nada; el reloj de 1 s dispara a los 300 s."""
        r = ayuda.corre(ESC["ESC-30"])
        ts = [t for t, _ in r["avisos"]]
        print("  T1.7 ESC-30: mensajes en t=0, 5 y 360; aviso en t=%s s (T = 300 s) sin mensajes en medio" % ts)
        self.assertEqual(ts, [300])

    def test_recuperacion_tras_reiniciar(self):
        """Se corta a mitad de ESC-09 (t=150), se crea un Motor nuevo sobre el MISMO archivo y se continua."""
        e = ESC["ESC-09"]
        db, mot, rel = ayuda.nuevo()
        mitad = dict(e, eventos=[ev for ev in e["eventos"] if ev["t"] <= 150])
        ayuda.corre(mitad, db_motor=(db, mot, rel))
        activos = len(db.objetos())
        print("  T1.7 antes de reiniciar: %d objeto activo en SQLite, cola=%d" % (activos, db.tam_cola()))
        db2 = almacen.Almacen(db.ruta)               # proceso nuevo: nada en memoria
        mot2 = motor.Motor(db2, ayuda.cfg_base())
        print("  T1.7 tras reiniciar: %d objeto recuperado, primera vez en zona=%s" % (
            len(db2.objetos()), db2.objetos()[0]["zonas"]["no_estacionar"]["primera"]))
        self.assertEqual(len(db2.objetos()), 1)
        # continuar: tick virtual hasta t=310 desde el estado recuperado, sin mensajes
        base = mitad["eventos"][0]["t"]
        import escenario
        t0 = escenario.mensajes(e, "2031-05-01", "x-")[0][1]["after"]["frame_time"]
        for s in range(150, 311):
            mot2.tick(t0 + s)
        filas = db2.con.execute("SELECT tipo FROM cola").fetchall()
        print("  T1.7 tras reiniciar y avanzar el reloj a t=310: cola=%s" % [f["tipo"] for f in filas])
        self.assertEqual([f["tipo"] for f in filas].count("creacion"), 1)

    def test_estado_por_objeto_campos(self):
        db, mot, rel = ayuda.nuevo()
        ayuda.corre(dict(ESC["ESC-09"], eventos=ESC["ESC-09"]["eventos"][:3]), db_motor=(db, mot, rel))
        o = db.objetos()[0]
        print("  T1.7 campos del objeto:", sorted(o))
        for campo in ("zonas", "ultima_vista", "stationary"):
            self.assertIn(campo, o)
        self.assertIn("primera", o["zonas"]["no_estacionar"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
