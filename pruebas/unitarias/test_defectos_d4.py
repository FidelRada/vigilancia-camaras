"""Defectos D4: `reintentar_fallidos` conserva la foto, migracion de `fallidos.foto_de` y latido de Frigate real (`frigate/stats`)."""
import os
import sqlite3
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import ayuda  # noqa: E402,F401  (ajusta sys.path)
from conector_condo import alertas, almacen, app, cli, entrega  # noqa: E402,F401


def _bd():
    f = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    f.close()
    return f.name


class TestFotoEnFallidos(unittest.TestCase):
    def test_a_fallidos_conserva_foto_y_reintento_la_reenvia(self):
        ruta = _bd()
        db = almacen.Almacen(ruta)
        db.encola("condo.incidencia", "crear", "incidencia", "k1", {"a": 1}, foto_de="obj-77")
        fila = db.cabeza()
        ent = entrega.Entregador.__new__(entrega.Entregador)      # solo se prueba _a_fallidos: sin red
        ent.db = db
        ent.alertas = type("A", (), {"emitir": lambda *a, **k: None})()
        ent._a_fallidos(fila, "http_422", 422)
        self.assertEqual(db.con.execute("SELECT foto_de FROM fallidos").fetchone()["foto_de"], "obj-77")
        os.environ["DB"] = ruta
        cli.main(["reintentar_fallidos"])
        self.assertEqual(db.cabeza()["foto_de"], "obj-77")
        self.assertEqual(db.tam_fallidos(), 0)

    def test_migracion_agrega_columna_a_base_antigua(self):
        ruta = _bd()
        con = sqlite3.connect(ruta)
        con.execute("CREATE TABLE fallidos(seq INTEGER PRIMARY KEY, modelo TEXT, metodo TEXT, tipo TEXT, clave TEXT, cuerpo TEXT,"
                    " motivo TEXT, codigo INTEGER, intentos INTEGER, fallido_en REAL)")
        con.execute("INSERT INTO fallidos(seq,clave) VALUES(1,'vieja')")
        con.commit()
        con.close()
        db = almacen.Almacen(ruta)
        db2 = almacen.Almacen(ruta)                          # idempotente
        fila = db.con.execute("SELECT * FROM fallidos").fetchone()
        self.assertIsNone(fila["foto_de"])
        self.assertEqual(db2.tam_fallidos(), 1)


class TestLatidoFrigate(unittest.TestCase):
    def test_stats_cuenta_como_prueba_de_vida(self):
        a = app.Servicio.__new__(app.Servicio)
        a.available = {"valor": "online", "ts": time.time() - 1000, "camaras": {}}
        a.al_mensaje("frigate/stats", b'{"service":{}}', 1, False, False)
        self.assertLess(time.time() - a.available["ts"], 5)
        self.assertEqual(a.available["valor"], "online")


if __name__ == "__main__":
    unittest.main()
