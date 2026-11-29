"""Correccion del bloque B (H1, H2 del auditor adversarial; Fase 3, T3.3/T3.4). Sin Docker, con sockets reales en 127.0.0.1.
H1: el plazo de lectura del clip es TOTAL (reloj de pared) y no por operacion de socket: un origen que gotea 1 byte cada 0,25 s
nunca dispara el plazo por operacion, pero si el total. H2: una copia irrecuperable (origen sin clip, clip sobre el limite) no se
reintenta para siempre ni bloquea la cola: se marca en Odoo con motivo y se deja de listar."""
import http.server
import os
import sys
import threading
import time
import unittest
import urllib.error

sys.path.insert(0, os.path.dirname(__file__))
import ayuda  # noqa: E402,F401
import test_copia as tc  # noqa: E402
from conector_condo import app, clip_api, copia  # noqa: E402

TOKEN = "tok-prueba-del-servicio"


class Gotea(http.server.BaseHTTPRequestHandler):
    """Anuncia 100000 bytes y entrega 1 cada `pausa` s durante `dura` s (un origen lento: cada recv() llega a tiempo)."""
    pausa, dura = 0.25, 6.0

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", "100000")
        self.end_headers()
        fin = time.time() + self.dura
        try:
            while time.time() < fin:
                self.wfile.write(b"x")
                self.wfile.flush()
                time.sleep(self.pausa)
        except OSError:
            pass

    def log_message(self, *a):
        pass


def servidor_lento():
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Gotea)
    s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


class TestH1PlazoTotal(unittest.TestCase):
    def setUp(self):
        self.s = servidor_lento()
        self.url = "http://127.0.0.1:%d" % self.s.server_address[1]
        self.addCleanup(self.s.shutdown)

    def test_abre_origen_corta_al_plazo_total_aunque_cada_recv_llegue_a_tiempo(self):
        t0 = time.time()
        with self.assertRaises((TimeoutError, OSError, urllib.error.URLError)):
            clip_api._abre_origen(self.url + "/api/events/e1/clip.mp4", 1.0, 25 * 1024 * 1024)
        self.assertLess(time.time() - t0, 3.0, "el plazo debe ser total (1 s), no por operacion de socket")

    def test_el_endpoint_del_conector_da_502_al_plazo_total(self):
        api = clip_api.ClipApi(TOKEN, self.url, 25 * 1024 * 1024, timeout=1.0)
        t0 = time.time()
        cod, _, _ = api.maneja("GET", "/clip/e1", {"Authorization": "Bearer " + TOKEN})
        self.assertEqual(cod, 502)
        self.assertLess(time.time() - t0, 3.0)

    def test_la_copia_corta_la_descarga_al_plazo_total(self):
        c, db, al, odoo, origen, _ = tc.montaje([], {}, timeout_s=1)
        c.frigate = self.url
        t0 = time.time()
        with self.assertRaises((TimeoutError, OSError, urllib.error.URLError)):
            c._descarga("e1", 25 * 1024 * 1024)
        self.assertLess(time.time() - t0, 3.0)

    def test_un_clip_normal_sigue_pasando_y_el_tope_sigue_valiendo(self):
        class Rapido(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Length", "3000")
                self.end_headers()
                self.wfile.write(b"A" * 3000)

            def log_message(self, *a):
                pass
        s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Rapido)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.shutdown)
        u = "http://127.0.0.1:%d/api/events/e1/clip.mp4" % s.server_address[1]
        self.assertEqual(clip_api._abre_origen(u, 5.0, 25 * 1024 * 1024), (200, b"A" * 3000))
        self.assertEqual(clip_api._abre_origen(u, 5.0, 1000)[0], 413)

    def test_conector_limita_transmisiones_simultaneas(self):
        api = clip_api.ClipApi(TOKEN, self.url, 25 * 1024 * 1024, timeout=3.0)
        res = []
        hilos = [threading.Thread(target=lambda: res.append(api.maneja("GET", "/clip/e1", {"Authorization": "Bearer " + TOKEN})[0]))
                 for _ in range(6)]
        t0 = time.time()
        for h in hilos:
            h.start()
        for h in hilos:
            h.join(10)
        self.assertIn(503, res, "con 6 simultaneas alguna debe recibir 503 (ocupado): %s" % res)
        self.assertLess(time.time() - t0, 8.0)


class TestH2Irrecuperables(unittest.TestCase):
    def test_sin_clip_terminal_se_marca_en_odoo_con_motivo_y_no_se_reintenta(self):
        c, db, al, odoo, origen, _ = tc.montaje([tc.item(5, "perdido")], {})
        tc.corre(c, pasos=60)
        self.assertEqual(odoo.marcadas, [(5, "sin_clip")], "el conector debe cerrar la copia irrecuperable en Odoo")
        n = len(origen.pedidos)
        tc.corre(c, pasos=20, t0=9000.0)
        self.assertEqual(len(origen.pedidos), n, "no se vuelve a pedir al origen")
        self.assertEqual(odoo.marcadas.count((5, "sin_clip")), 1, "se marca una sola vez")

    def test_sobre_el_limite_se_marca_con_motivo(self):
        c, db, al, odoo, origen, _ = tc.montaje([tc.item(6, "grande")], {"grande": b"x" * (2 * tc.MB)})
        c.max_bytes = tc.MB
        tc.corre(c, pasos=10)
        self.assertEqual(odoo.marcadas, [(6, "sobre_limite")])

    def test_si_odoo_cae_al_marcar_se_reintenta(self):
        c, db, al, odoo, origen, _ = tc.montaje([tc.item(7, "perdido")], {})
        t = tc.corre(c, pasos=20)               # llega a sin_clip y marca
        self.assertEqual(odoo.marcadas, [(7, "sin_clip")])
        c2, db2, al2, odoo2, origen2, _ = tc.montaje([tc.item(8, "perdido")], {})
        orig = odoo2.post

        def cae_al_marcar(m, me, a):
            if me == "marcar_copia_irrecuperable" and not odoo2.marcadas and not getattr(odoo2, "ya", False):
                odoo2.ya = True
                raise OSError("caido")
            return orig(m, me, a)
        c2._post_f = cae_al_marcar
        tc.corre(c2, pasos=40)
        self.assertEqual(odoo2.marcadas, [(8, "sin_clip")], "tras caer Odoo, vuelve a intentar marcar")

    def test_una_incidencia_inexistente_en_odoo_se_cierra_y_no_tapa_a_las_demas(self):
        """Filas viejas de incidencias que Odoo ya no tiene (404) no se reintentan para siempre ni dejan sin turno a las nuevas."""
        c, db, al, odoo, origen, _ = tc.montaje([tc.item(1000, "perdido")], {})
        for i in range(1, 31):
            db.con.execute("INSERT INTO copia_estado(incidencia_id,frigate_id,estado,intentos,ultimo_error,actualizado) VALUES(?,?,?,?,?,?)",
                           (i, "viejo%d" % i, "sin_clip", 6, "sin_clip", 1.0))
        orig = odoo.post

        def post(m, me, a):
            if me == "marcar_copia_irrecuperable" and a["incidencia_id"] < 1000:
                odoo.llamadas.append("404:%d" % a["incidencia_id"])
                return 404, {}
            return orig(m, me, a)
        c._post_f = post
        tc.corre(c, pasos=40)
        self.assertIn((1000, "sin_clip"), odoo.marcadas, "la nueva se marca aunque haya 30 viejas inexistentes")
        self.assertEqual(db.con.execute("SELECT count(*) FROM copia_estado WHERE marcada=0").fetchone()[0], 0)
        self.assertEqual(len([x for x in odoo.llamadas if str(x).startswith("404:")]), 30, "cada vieja se intenta una sola vez")

    def test_la_columna_nueva_se_migra_en_una_base_vieja(self):
        import sqlite3
        d = os.path.join(__import__("tempfile").mkdtemp(), "v.db")
        con = sqlite3.connect(d)
        con.execute("CREATE TABLE copia_estado(incidencia_id INTEGER PRIMARY KEY, frigate_id TEXT NOT NULL, estado TEXT NOT NULL DEFAULT 'pendiente', "
                    "intentos INTEGER DEFAULT 0, proximo REAL DEFAULT 0, ultimo_error TEXT, actualizado REAL)")
        con.execute("INSERT INTO copia_estado(incidencia_id, frigate_id, estado) VALUES(1, 'a', 'sin_clip')")
        con.commit()
        con.close()
        c, db, al, odoo, origen, _ = tc.montaje([], {}, ruta=d)
        tc.corre(c, pasos=3)
        self.assertEqual(odoo.marcadas, [(1, "sin_clip")], "una fila terminal de una version anterior tambien se cierra en Odoo")


if __name__ == "__main__":
    unittest.main()
