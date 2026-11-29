"""T3.3 (lado conector): endpoint interno GET /clip/<frigate_id> con token de servicio Odoo -> conector. Sin Docker.

Ataques que se reproducen: sin token, token malo (misma y distinta longitud), token por query string, token vacio con secreto
vacio, id con `../`, `%2e%2e`, CRLF, barra, query, id enorme, metodos distintos de GET con token valido, redireccion del origen,
clip sobre el limite. Ninguno debe tocar `/control/*` ni `DELETE` del origen (simulador)."""
import http.client
import http.server
import os
import socket
import sys
import threading
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import ayuda  # noqa: E402,F401
from conector_condo import app, clip_api  # noqa: E402

TOKEN = "tok-prueba-del-servicio"
CLIP = b"CLIP-SINTETICO-SIMULADOR" * 50


class OrigenFalso(http.server.BaseHTTPRequestHandler):
    """Imita la API interna del simulador/Frigate y anota TODA peticion que le llega."""
    vistas = []
    clip = CLIP
    modo = "normal"

    def _anota(self):
        OrigenFalso.vistas.append((self.command, self.path))

    def do_GET(self):
        self._anota()
        if self.path == "/api/events/ok1/clip.mp4":
            if OrigenFalso.modo == "redirige":
                self.send_response(302)
                self.send_header("Location", "/control/estado")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Length", str(len(OrigenFalso.clip)))
            self.end_headers()
            self.wfile.write(OrigenFalso.clip)
            return
        self.send_response(404)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_DELETE(self):
        self._anota()
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()

    do_POST = do_PUT = do_DELETE

    def log_message(self, *a):
        pass


def arranca(clase, **kw):
    s = http.server.HTTPServer(("127.0.0.1", 0), clase)
    s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


class FalsoSvc:
    def __init__(self, api):
        self.clip_api = api


def crudo(puerto, linea, cabeceras=(), cuerpo=b""):
    """Peticion HTTP/1.1 escrita a mano (http.client normaliza rutas y no deja probar `%2e%2e` ni CRLF)."""
    c = socket.create_connection(("127.0.0.1", puerto), timeout=5)
    msg = linea.encode("latin-1") + b"\r\nHost: x\r\nConnection: close\r\n" + b"".join(h.encode("latin-1") + b"\r\n" for h in cabeceras)
    msg += b"Content-Length: %d\r\n\r\n" % len(cuerpo) + cuerpo
    c.sendall(msg)
    datos = b""
    while True:
        try:
            x = c.recv(65536)
        except OSError:
            break
        if not x:
            break
        datos += x
    c.close()
    cab, _, cuerpo_r = datos.partition(b"\r\n\r\n")
    codigo = int(cab.split(b" ", 2)[1]) if cab else 0
    return codigo, cab.decode("latin-1"), cuerpo_r


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.origen = arranca(OrigenFalso)
        cls.frigate = "http://127.0.0.1:%d" % cls.origen.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.origen.shutdown()

    def setUp(self):
        OrigenFalso.vistas.clear()
        OrigenFalso.clip, OrigenFalso.modo = CLIP, "normal"
        self.api = clip_api.ClipApi(TOKEN, self.frigate, max_bytes=len(CLIP) + 10, timeout=3)
        self.srv = app.crea_servidor(FalsoSvc(self.api), 0, "127.0.0.1")
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.puerto = self.srv.server_address[1]

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def aut(self, tok=TOKEN):
        return ["Authorization: Bearer " + tok]


class TestSinToken(Base):
    def test_sin_token_401_y_no_toca_el_origen(self):
        c, cab, cuerpo = crudo(self.puerto, "GET /clip/ok1 HTTP/1.1")
        self.assertEqual(c, 401)
        self.assertIn("WWW-Authenticate", cab)
        self.assertNotIn(b"CLIP-SINTETICO", cuerpo)
        self.assertEqual(OrigenFalso.vistas, [])

    def test_token_malo_misma_longitud_y_distinta(self):
        for tok in ("x" * len(TOKEN), "corto", TOKEN + "x", "", " "):
            c, _, _ = crudo(self.puerto, "GET /clip/ok1 HTTP/1.1", ["Authorization: Bearer " + tok])
            self.assertEqual(c, 401, tok)
        self.assertEqual(OrigenFalso.vistas, [])

    def test_token_por_query_string_no_vale(self):
        for q in ("token=" + TOKEN, "access_token=" + TOKEN):
            c, _, _ = crudo(self.puerto, "GET /clip/ok1?%s HTTP/1.1" % q)
            self.assertEqual(c, 401)
        self.assertEqual(OrigenFalso.vistas, [])

    def test_otro_esquema_o_cabecera_no_vale(self):
        for h in ("Authorization: Basic " + TOKEN, "Authorization: " + TOKEN, "X-Token: " + TOKEN, "Authorization: Bearer"):
            c, _, _ = crudo(self.puerto, "GET /clip/ok1 HTTP/1.1", [h])
            self.assertEqual(c, 401, h)
        self.assertEqual(OrigenFalso.vistas, [])

    def test_secreto_vacio_falla_cerrado(self):
        api = clip_api.ClipApi("", self.frigate, max_bytes=100)
        for h in (["Authorization: Bearer "], ["Authorization: Bearer x"], []):
            c, _, _ = api.maneja("GET", "/clip/ok1", {k.split(": ")[0]: k.split(": ")[1] for k in h})
            self.assertEqual(c, 401)
        self.assertEqual(OrigenFalso.vistas, [])

    def test_token_de_otro_tipo_clave_del_bot(self):
        # la clave del bot de Odoo o el token de otro servicio no abre el clip (solo el secreto token_clip_servicio)
        c, _, _ = crudo(self.puerto, "GET /clip/ok1 HTTP/1.1", ["Authorization: Bearer clave-del-bot-0000"])
        self.assertEqual(c, 401)

    def test_comparacion_en_tiempo_constante(self):
        import inspect
        src = inspect.getsource(clip_api)
        self.assertIn("compare_digest", src)
        self.assertNotIn("== self.token", src)


class TestSSRF(Base):
    def test_ids_maliciosos_con_token_valido_no_llegan_al_origen(self):
        malos = ["../control/estado", "..%2fcontrol%2festado", "%2e%2e/control/estado", "%2e%2e", "ok1/../../control/estado",
                 "ok1%0d%0aX-Inyectado:1", "ok1%0aDELETE", "a/b", "ok1?x=1", "ok1%3fx", "ok1%23", "a..b", ".ok1", "-ok1",
                 "a" * 65, "a" * 5000, "ok1%00", "%C3%B1", "ok1%2fclip", "ok1;x", "ok1%5c..%5c", "..", ".", ""]
        for i in malos:
            c, _, cuerpo = crudo(self.puerto, "GET /clip/%s HTTP/1.1" % i, self.aut())
            self.assertIn(c, (400, 404, 414), i)
            self.assertNotIn(b"CLIP-SINTETICO", cuerpo)
        self.assertEqual(OrigenFalso.vistas, [], "algun id malicioso llego al origen")

    def test_rutas_fuera_de_clip_con_token(self):
        for r in ("/clip", "/clip/", "/clip//ok1", "/Clip/ok1", "/clip/ok1/", "/clip/ok1/extra", "/x/../clip/ok1"):
            c, _, cuerpo = crudo(self.puerto, "GET %s HTTP/1.1" % r, self.aut())
            self.assertNotEqual(c, 200, r)
            self.assertNotIn(b"CLIP-SINTETICO", cuerpo)
        self.assertEqual(OrigenFalso.vistas, [])

    def test_salto_de_linea_final_no_pasa_la_lista_blanca(self):
        api = self.api
        for ruta in ("/clip/ok1\n", "/clip/ok1\r\n", "/clip/ok1 ", "/clip/ok1\x00"):
            c, _, _ = api.maneja("GET", ruta, {"Authorization": "Bearer " + TOKEN})
            self.assertEqual(c, 400, repr(ruta))
        self.assertEqual(OrigenFalso.vistas, [])

    def test_redireccion_del_origen_no_se_sigue(self):
        OrigenFalso.modo = "redirige"
        c, _, cuerpo = crudo(self.puerto, "GET /clip/ok1 HTTP/1.1", self.aut())
        self.assertEqual(c, 502)
        self.assertEqual(OrigenFalso.vistas, [("GET", "/api/events/ok1/clip.mp4")])     # no pidio /control/estado


class TestMetodos(Base):
    def test_metodos_distintos_de_get_con_token_valido(self):
        for m in ("POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"):
            c, cab, cuerpo = crudo(self.puerto, "%s /clip/ok1 HTTP/1.1" % m, self.aut(), b"x" if m in ("POST", "PUT") else b"")
            self.assertEqual(c, 405, m)
            self.assertIn("Allow: GET", cab)
        self.assertEqual(OrigenFalso.vistas, [], "un metodo no-GET toco el origen")

    def test_metodos_sin_token_dan_401_no_405(self):
        for m in ("POST", "PUT", "DELETE"):
            c, _, _ = crudo(self.puerto, "%s /clip/ok1 HTTP/1.1" % m)
            self.assertEqual(c, 401, m)
        self.assertEqual(OrigenFalso.vistas, [])

    def test_solo_get_al_origen(self):
        crudo(self.puerto, "GET /clip/ok1 HTTP/1.1", self.aut())
        self.assertEqual({m for m, _ in OrigenFalso.vistas}, {"GET"})


class TestClip(Base):
    def test_clip_valido_bytes_exactos_y_cabeceras_fijas(self):
        c, cab, cuerpo = crudo(self.puerto, "GET /clip/ok1 HTTP/1.1", self.aut() + ["Range: bytes=0-5"])
        self.assertEqual(c, 200)
        self.assertEqual(cuerpo, CLIP)
        low = cab.lower()
        self.assertIn("content-type: video/mp4", low)
        self.assertIn("cache-control: no-store", low)
        self.assertIn("x-content-type-options: nosniff", low)
        self.assertNotIn(TOKEN.lower(), low)
        self.assertEqual(OrigenFalso.vistas, [("GET", "/api/events/ok1/clip.mp4")])

    def test_content_type_ignora_el_del_origen(self):
        c, cab, _ = crudo(self.puerto, "GET /clip/ok1 HTTP/1.1", self.aut())
        self.assertEqual(cab.lower().count("\ncontent-type:"), 1)

    def test_clip_inexistente_404(self):
        c, _, _ = crudo(self.puerto, "GET /clip/noexiste HTTP/1.1", self.aut())
        self.assertEqual(c, 404)

    def test_clip_sobre_el_limite_413_sin_servirlo(self):
        OrigenFalso.clip = b"x" * (len(CLIP) + 11)
        c, _, cuerpo = crudo(self.puerto, "GET /clip/ok1 HTTP/1.1", self.aut())
        self.assertEqual(c, 413)
        self.assertLess(len(cuerpo), 200)

    def test_clip_en_el_limite_exacto_pasa(self):
        OrigenFalso.clip = b"y" * (len(CLIP) + 10)
        c, _, cuerpo = crudo(self.puerto, "GET /clip/ok1 HTTP/1.1", self.aut())
        self.assertEqual((c, len(cuerpo)), (200, len(CLIP) + 10))

    def test_origen_caido_502_sin_filtrar_url_ni_token(self):
        api = clip_api.ClipApi(TOKEN, "http://127.0.0.1:9", max_bytes=100, timeout=1)
        c, _, cuerpo = api.maneja("GET", "/clip/ok1", {"Authorization": "Bearer " + TOKEN})
        self.assertEqual(c, 502)
        self.assertNotIn(TOKEN.encode(), cuerpo)
        self.assertNotIn(b"127.0.0.1", cuerpo)

    def test_el_token_no_aparece_en_el_registro(self):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            crudo(self.puerto, "GET /clip/ok1 HTTP/1.1", self.aut())
            crudo(self.puerto, "GET /clip/ok1 HTTP/1.1", self.aut("mal-" + TOKEN))
            crudo(self.puerto, "GET /clip/..%2f HTTP/1.1", self.aut())
        self.assertNotIn(TOKEN, buf.getvalue())
        self.assertNotIn("mal-", buf.getvalue())


class TestRutasPreexistentes(Base):
    def test_estado_y_salud_siguen_sin_token(self):
        class S(FalsoSvc):
            def estado(self):
                return {"ok": 1}
        self.srv.shutdown()
        self.srv.server_close()
        self.srv = app.crea_servidor(S(self.api), 0, "127.0.0.1")
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        puerto = self.srv.server_address[1]
        c = http.client.HTTPConnection("127.0.0.1", puerto, timeout=3)
        c.request("GET", "/")
        self.assertEqual(c.getresponse().status, 200)
        c.request("GET", "/estado")
        self.assertEqual(c.getresponse().status, 200)


if __name__ == "__main__":
    unittest.main()
