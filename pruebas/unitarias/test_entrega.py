"""T1.13, T1.15: cola de salida, reintentos con tope, fallidos, 401, duplicado como exito (servidor HTTP falso en proceso)."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import http.server

sys.path.insert(0, os.path.dirname(__file__))
import ayuda  # noqa: E402
from conector_condo import alertas, almacen, entrega  # noqa: E402


class Falso:
    """Servidor que responde segun una lista de codigos programada (el ultimo se repite)."""
    def __init__(self):
        self.codigos, self.recibidos, self.srv = [200], [], None

    def arranca(self, puerto):
        falso = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                cuerpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                cod = falso.codigos.pop(0) if len(falso.codigos) > 1 else falso.codigos[0]
                falso.recibidos.append((cod, cuerpo["vals"].get("clave_idempotencia")))
                r = b'{"name":"x","message":"clave_idempotencia_unica"}' if cod == 409 else b'{"id":1,"t4":1.0,"t5":2.0}'
                self.send_response(cod)
                self.send_header("Content-Length", str(len(r)))
                self.end_headers()
                self.wfile.write(r)

            def log_message(self, *a):
                pass
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", puerto), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def para(self):
        self.srv.shutdown()
        self.srv.server_close()


def libre():
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def montaje(tope=4, ruta=None):
    d = tempfile.mkdtemp()
    db = almacen.Almacen(ruta or os.path.join(d, "c.db"))
    cfg = ayuda.cfg_base()
    cfg["entrega"] = {"backoff_base_s": 0.05, "backoff_max_s": 0.2, "tope_reintentos": tope}
    al = alertas.Alertas(db, os.path.join(d, "alertas.json"), antirrepeticion_s=0)
    puerto = libre()
    ent = entrega.Entregador(db, cfg, al, "http://127.0.0.1:%d" % puerto, "http://127.0.0.1:1", "clave", "condo")
    return db, al, ent, puerto, d


def encola(db, n, prefijo="k"):
    for i in range(n):
        db.encola("condo.incidencia", "recibir_evento", "creacion", "%s%d|R" % (prefijo, i),
                  {"frigate_id": "%s%d" % (prefijo, i), "regla": "R", "camara": "c", "clave_idempotencia": "%s%d|R" % (prefijo, i)})


def espera(f, t=10):
    fin = time.time() + t
    while time.time() < fin:
        if f():
            return True
        time.sleep(0.02)
    return False


class TestEntrega(unittest.TestCase):
    def test_apagado_acumula_y_al_volver_entrega_en_orden(self):
        db, al, ent, puerto, _ = montaje(tope=50)
        encola(db, 50)
        ent.start()
        time.sleep(0.8)                                        # el servidor esta apagado: reintenta, no pierde
        self.assertEqual(db.tam_cola(), 50)
        f = Falso()
        f.arranca(puerto)
        self.assertTrue(espera(lambda: db.tam_cola() == 0))
        orden = [c for _, c in f.recibidos if c]   # sin las mail.activity de alerta
        print("  T1.13 servidor apagado: 50 en disco (cola=50); al encenderlo se entregan %d en orden FIFO; reintentos=%d" % (
            len(orden), db.contador("reintentos")))
        self.assertEqual(orden, ["k%d|R" % i for i in range(50)])
        ent.parar()
        f.para()

    def test_400_a_fallidos_sin_reintento(self):
        db, al, ent, puerto, d = montaje()
        f = Falso()
        f.codigos = [400]
        f.arranca(puerto)
        encola(db, 1)
        ent.start()
        self.assertTrue(espera(lambda: db.tam_fallidos() == 1))
        time.sleep(0.5)
        inc = [r for r in f.recibidos if r[1]]          # (las demas peticiones son la mail.activity de la alerta)
        print("  T1.13 400: fallidos=%d, peticiones de la incidencia=%d (sin reintento infinito), alerta=%s, actividades de alerta=%d" % (
            db.tam_fallidos(), len(inc), list(al.activas()), len(f.recibidos) - len(inc)))
        self.assertEqual(len(inc), 1)
        self.assertIn("fallidos_no_vacia", al.activas())
        ent.parar()
        f.para()

    def test_503_reintenta_con_retroceso_hasta_exito(self):
        db, al, ent, puerto, _ = montaje(tope=6)
        f = Falso()
        f.codigos = [503, 503, 503, 200]
        f.arranca(puerto)
        encola(db, 1)
        ent.start()
        self.assertTrue(espera(lambda: db.tam_cola() == 0))
        print("  T1.13 503 x3 y luego 200: peticiones=%s reintentos=%d fallidos=%d" % ([c for c, _ in f.recibidos], db.contador("reintentos"), db.tam_fallidos()))
        self.assertEqual([c for c, _ in f.recibidos], [503, 503, 503, 200])
        ent.parar()
        f.para()

    def test_503_permanente_pasa_a_fallidos_tras_el_tope(self):
        db, al, ent, puerto, _ = montaje(tope=4)
        f = Falso()
        f.codigos = [503]
        f.arranca(puerto)
        encola(db, 2)
        ent.start()
        self.assertTrue(espera(lambda: db.tam_fallidos() == 2, 15))
        motivo = db.con.execute("SELECT motivo, intentos FROM fallidos LIMIT 1").fetchone()
        print("  T1.13 503 permanente con tope 4: fallidos=2, motivo=%s, intentos=%d, alerta=%s" % (motivo["motivo"], motivo["intentos"], list(al.activas())))
        self.assertIn("tope_reintentos", motivo["motivo"])
        ent.parar()
        f.para()

    def test_oficina_inaccesible_no_agota_el_tope_y_entrega_al_volver(self):
        """D3: con la oficina caida (puerto cerrado) los reintentos superan el tope y el evento NO pasa a fallidos; al volver se entrega."""
        db, al, ent, puerto, _ = montaje(tope=3)
        encola(db, 2)
        ent.start()
        self.assertTrue(espera(lambda: db.contador("reintentos") >= 8, 20))      # muy por encima del tope (3)
        self.assertEqual((db.tam_cola(), db.tam_fallidos()), (2, 0))
        self.assertIn("odoo_inaccesible", al.activas())
        f = Falso()
        f.codigos = [200]
        f.arranca(puerto)
        self.assertTrue(espera(lambda: db.tam_cola() == 0, 15))
        self.assertEqual(db.tam_fallidos(), 0)
        ent.parar()
        f.para()

    def test_502_del_proxy_no_agota_el_tope_pero_500_si(self):
        """D3: 502/504 (el proxy no alcanza a Odoo) esperan en la cola; un 500 permanente sigue yendo a fallidos tras el tope."""
        for cod, a_fallidos in ((502, False), (504, False), (500, True)):
            db, al, ent, puerto, _ = montaje(tope=3)
            f = Falso()
            f.codigos = [cod]
            f.arranca(puerto)
            encola(db, 1)
            ent.start()
            if a_fallidos:
                self.assertTrue(espera(lambda: db.tam_fallidos() == 1, 15), cod)
            else:
                self.assertTrue(espera(lambda: db.contador("reintentos") >= 8, 20), cod)
                self.assertEqual((db.tam_cola(), db.tam_fallidos()), (1, 0), cod)
                f.codigos = [200]
                self.assertTrue(espera(lambda: db.tam_cola() == 0, 15), cod)
            ent.parar()
            f.para()

    def test_401_detiene_la_cola_sin_consumirla_y_alerta(self):
        db, al, ent, puerto, _ = montaje()
        f = Falso()
        f.codigos = [401]
        f.arranca(puerto)
        encola(db, 5)
        ent.start()
        self.assertTrue(espera(lambda: db.meta("cola_detenida")))
        time.sleep(0.6)
        inc = [r for r in f.recibidos if r[1]]
        print("  T1.15 401: cola detenida=%s, en cola=%d de 5 (nada consumido), peticiones de incidencia=%d, alertas=%s" % (
            db.meta("cola_detenida")["codigo"], db.tam_cola(), len(inc), list(al.activas())))
        self.assertEqual((db.tam_cola(), db.tam_fallidos(), len(inc)), (5, 0, 1))
        self.assertIn("auth_odoo_401", al.activas())
        f.codigos = [200]                      # la clave se repone: solo una operacion humana reanuda
        time.sleep(0.5)
        self.assertEqual(db.tam_cola(), 5)
        db.con.execute("DELETE FROM meta WHERE k='cola_detenida'")
        self.assertTrue(espera(lambda: db.tam_cola() == 0))
        ent.parar()
        f.para()

    def test_clave_duplicada_es_exito_y_se_actualiza(self):
        db, al, ent, puerto, _ = montaje()
        f = Falso()
        f.codigos = [409, 200]
        f.arranca(puerto)
        encola(db, 1)
        ent.start()
        self.assertTrue(espera(lambda: db.tam_cola() == 0 and len(f.recibidos) == 2))
        print("  T1.15 409 clave duplicada: tratado como exito (%d) y reenviado como actualizacion; recibidos=%s" % (
            db.contador("duplicados_tratados_como_exito"), f.recibidos))
        self.assertEqual(db.contador("duplicados_tratados_como_exito"), 1)
        self.assertEqual(db.tam_fallidos(), 0)
        ent.parar()
        f.para()

    def test_la_cola_sobrevive_a_un_reinicio(self):
        db, al, ent, puerto, d = montaje()
        encola(db, 50)
        db2 = almacen.Almacen(db.ruta)                          # proceso nuevo sobre el mismo archivo (equivale a kill -9)
        print("  T1.13 tras 'reiniciar' (nueva conexion al archivo SQLite WAL): %d en cola" % db2.tam_cola())
        self.assertEqual(db2.tam_cola(), 50)
        self.assertEqual(db2.con.execute("PRAGMA journal_mode").fetchone()[0], "wal")


if __name__ == "__main__":
    unittest.main(verbosity=1)
