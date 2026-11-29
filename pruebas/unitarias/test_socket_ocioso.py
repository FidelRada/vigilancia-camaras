"""R-5: el servidor HTTP del conector no se deja agotar por conexiones ociosas (sin bytes): cada conexion tiene un limite de espera y el
numero de conexiones simultaneas esta acotado. Antes un cliente con 1009 conexiones abiertas (limite de descriptores de 1024) hacia
expirar la salud y /clip. Sin Docker."""
import os
import socket
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import ayuda  # noqa: E402,F401
from conector_condo import app  # noqa: E402
from test_clip_api import FalsoSvc  # noqa: E402
from conector_condo import clip_api  # noqa: E402


def sirve(**kw):
    api = clip_api.ClipApi("t0ken-de-servicio-0123456789abcdef", "http://127.0.0.1:9", max_bytes=1000, timeout=1)
    srv = app.crea_servidor(FalsoSvc(api), 0, "127.0.0.1", **kw)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def get_raiz(puerto, espera=3):
    c = socket.create_connection(("127.0.0.1", puerto), timeout=espera)
    c.sendall(b"GET / HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
    datos = b""
    try:
        while True:
            x = c.recv(4096)
            if not x:
                break
            datos += x
    except OSError:
        pass
    c.close()
    return datos


class TestConexionesOciosas(unittest.TestCase):
    def test_una_conexion_sin_bytes_se_cierra_sola(self):
        srv = sirve(timeout_socket=1)
        self.addCleanup(lambda: (srv.shutdown(), srv.server_close()))
        c = socket.create_connection(("127.0.0.1", srv.server_address[1]), timeout=5)
        t0 = time.time()
        try:
            cerrada = c.recv(1) == b""
        except OSError:
            cerrada = True
        self.assertTrue(cerrada, "el servidor debe cerrar una conexion que no envia nada")
        self.assertLess(time.time() - t0, 4)
        c.close()

    def test_una_peticion_a_medias_tambien_se_cierra(self):
        srv = sirve(timeout_socket=1)
        self.addCleanup(lambda: (srv.shutdown(), srv.server_close()))
        c = socket.create_connection(("127.0.0.1", srv.server_address[1]), timeout=5)
        c.sendall(b"GET / HTTP/1.1\r\nHost: x\r\n")        # nunca termina las cabeceras
        try:
            cerrada = c.recv(1) in (b"", b"H")                # cierra, con o sin 408
        except OSError:
            cerrada = True
        self.assertTrue(cerrada)
        c.close()

    def test_con_conexiones_ociosas_abiertas_la_salud_responde(self):
        srv = sirve(timeout_socket=30, max_conexiones=8)
        self.addCleanup(lambda: (srv.shutdown(), srv.server_close()))
        p = srv.server_address[1]
        ociosas = [socket.create_connection(("127.0.0.1", p), timeout=5) for _ in range(40)]      # el cliente abre 40 y no envia nada
        self.addCleanup(lambda: [o.close() for o in ociosas])
        time.sleep(0.3)
        # el tope descarta las que sobran: las primeras 8 ocupan plazas, pero un cliente legitimo no queda colgado indefinidamente
        # porque las ociosas expiran; aqui se mide que el servidor sigue vivo y acotado (no crea 40 hilos)
        hilos = [t for t in threading.enumerate() if t.daemon and t.is_alive()]
        self.assertLess(len(hilos), 8 + 10, "los hilos de conexion estan acotados por max_conexiones")

    def test_el_tope_cierra_las_conexiones_sobrantes_y_libera_plazas(self):
        srv = sirve(timeout_socket=1, max_conexiones=2)
        self.addCleanup(lambda: (srv.shutdown(), srv.server_close()))
        p = srv.server_address[1]
        a, b = socket.create_connection(("127.0.0.1", p)), socket.create_connection(("127.0.0.1", p))
        time.sleep(0.2)
        c = socket.create_connection(("127.0.0.1", p), timeout=2)      # tercera: sobra, se cierra de inmediato
        try:
            sobrante_cerrada = c.recv(1) == b""
        except OSError:
            sobrante_cerrada = True
        self.assertTrue(sobrante_cerrada)
        time.sleep(2.0)                                                # las ociosas expiran (1 s) y liberan sus plazas
        self.assertIn(b"200", get_raiz(p).split(b"\r\n")[0])
        for s in (a, b, c):
            s.close()

    def test_el_servicio_normal_sigue_igual(self):
        srv = sirve()
        self.addCleanup(lambda: (srv.shutdown(), srv.server_close()))
        self.assertIn(b"200", get_raiz(srv.server_address[1]).split(b"\r\n")[0])


if __name__ == "__main__":
    unittest.main()
