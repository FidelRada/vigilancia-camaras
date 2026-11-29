"""T3.7: libro externo de borrados (libro_borrados_v2): migracion, reset, cli, sobrevive a reinicio. Sin Docker."""
import contextlib
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import ayuda  # noqa: E402
from conector_condo import almacen, cli  # noqa: E402


def ruta():
    return os.path.join(tempfile.mkdtemp(), "c.db")


class TestLibro(unittest.TestCase):
    def test_anota_y_es_idempotente(self):
        db = almacen.Almacen(ruta())
        self.assertTrue(db.libro_anota(1, 7, "e1", "descartada", "descartada", "ejecutada"))
        self.assertFalse(db.libro_anota(1, 7, "e1", "descartada", "descartada", "ejecutada"))
        self.assertTrue(db.libro_anota(1, 7, "e1", "descartada", "descartada", "ya_inexistente"))
        f = db.libro()[0]
        self.assertEqual((f["orden_id"], f["incidencia_id"], f["frigate_id"], f["motivo"], f["estado_final"], f["resultado"]),
                         (1, 7, "e1", "descartada", "descartada", "ejecutada"))
        self.assertGreater(f["fecha"], 0)

    def test_migracion_desde_tabla_vieja_sin_perder_ni_duplicar(self):
        r = ruta()
        con = sqlite3.connect(r)
        con.execute("CREATE TABLE libro_borrados(id INTEGER PRIMARY KEY AUTOINCREMENT, evidencia TEXT, motivo TEXT, fecha REAL)")
        con.executemany("INSERT INTO libro_borrados(evidencia,motivo,fecha) VALUES(?,?,?)", [("a", "descartada", 10.0), ("b", "plazo", 20.0)])
        con.commit()
        con.close()
        db = almacen.Almacen(r)
        self.assertEqual([(x["frigate_id"], x["motivo"], x["fecha"], x["resultado"]) for x in db.libro()],
                         [("a", "descartada", 10.0, "migrado"), ("b", "plazo", 20.0, "migrado")])
        for _ in range(3):                           # arranques repetidos (kill -9 incluido) no duplican
            almacen.Almacen(r)
        self.assertEqual(len(almacen.Almacen(r).libro()), 2)

    def test_reset_no_toca_el_libro_ni_lo_migrado(self):
        r = ruta()
        db = almacen.Almacen(r)
        db.libro_anota(1, 7, "e1", "descartada", "descartada", "ejecutada")
        db.reinicia()
        self.assertEqual(len(db.libro()), 1)
        self.assertEqual(len(almacen.Almacen(r).libro()), 1)     # y un arranque posterior tampoco lo altera

    def test_sobrevive_a_reinicio_y_a_kill9(self):
        r = ruta()
        db = almacen.Almacen(r)
        db.libro_anota(1, 7, "e1", "descartada", "descartada", "ejecutada")
        del db                                        # sin cierre ordenado (WAL, synchronous=FULL)
        self.assertEqual([x["frigate_id"] for x in almacen.Almacen(r).libro()], ["e1"])

    def test_cli_libro_exporta_json(self):
        r = ruta()
        db = almacen.Almacen(r)
        db.libro_anota(1, 7, "e1", "descartada", "descartada", "ejecutada")
        db.libro_anota(2, 8, "e2", "plazo", "", "fallida", "delete_503")
        os.environ["DB"] = r
        try:
            sal = io.StringIO()
            with contextlib.redirect_stdout(sal):
                cli.main(["libro"])
            todo = json.loads(sal.getvalue())["libro"]
            sal = io.StringIO()
            with contextlib.redirect_stdout(sal):
                cli.main(["libro", "--reaplicables"])
            reap = json.loads(sal.getvalue())["libro"]
        finally:
            del os.environ["DB"]
        self.assertEqual([x["frigate_id"] for x in todo], ["e1", "e2"])
        self.assertEqual([x["frigate_id"] for x in reap], ["e1"])
        self.assertEqual(set(todo[0]) >= {"orden_id", "incidencia_id", "frigate_id", "motivo", "estado_final", "resultado", "fecha"}, True)

    def test_cli_reset_no_borra_libro(self):
        r = ruta()
        db = almacen.Almacen(r)
        db.libro_anota(1, 7, "e1", "descartada", "descartada", "ejecutada")
        os.environ["DB"] = r
        os.environ["ALERTAS"] = os.path.join(os.path.dirname(r), "a.json")
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                cli.main(["reset"])
        finally:
            del os.environ["DB"], os.environ["ALERTAS"]
        self.assertEqual(len(almacen.Almacen(r).libro()), 1)


if __name__ == "__main__":
    unittest.main()
