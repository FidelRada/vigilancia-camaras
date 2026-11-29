"""T3.6: hilo de borrado del conector (sondeo, DELETE, reintento interno, libro, un solo marcar_resultado). Sin Docker."""
import json
import os
import sys
import tempfile
import threading
import unittest
import http.server

sys.path.insert(0, os.path.dirname(__file__))
import ayuda  # noqa: E402
from conector_condo import alertas, almacen, borrados  # noqa: E402


class OdooFalso:
    """Imita listar_pendientes / marcar_resultado de condo.orden_borrado (con la regla de una sola vez)."""
    def __init__(self, ordenes):
        self.ordenes = {o["id"]: dict(o, estado="pendiente") for o in ordenes}
        self.marcas, self.caido, self.codigo_listar = [], False, 200

    def post(self, modelo, metodo, args):
        if self.caido:
            raise OSError("odoo caido")
        if metodo == "listar_pendientes":
            if self.codigo_listar != 200:
                return self.codigo_listar, {}
            return 200, [o for o in self.ordenes.values() if o["estado"] == "pendiente"]
        self.marcas.append((args["orden_id"], args["resultado"]))
        o = self.ordenes[args["orden_id"]]
        if o["estado"] != "pendiente":
            return 400, {"message": "la orden ya esta %s: no se cambia" % o["estado"]}
        o["estado"] = args["resultado"]
        return 200, True


class OrigenFalso:
    def __init__(self, existentes=()):
        self.existentes, self.llamadas, self.rechazos, self.codigo = set(existentes), [], 0, 503

    def delete(self, eid):
        self.llamadas.append(eid)
        if self.rechazos:
            self.rechazos -= 1 if self.rechazos > 0 else 0
            return self.codigo
        if eid in self.existentes:
            self.existentes.discard(eid)
            return 200
        return 404


def orden(i, ref, motivo="descartada", inc=7):
    return {"id": i, "incidencia_id": [inc, "R / x"], "evidencia_ref": ref, "motivo": motivo, "intentos": 0}


def montaje(ordenes, existentes, ruta=None, tope=3, **cfgb):
    d = tempfile.mkdtemp()
    db = almacen.Almacen(ruta or os.path.join(d, "c.db"))
    al = alertas.Alertas(db, os.path.join(d, "a.json"), antirrepeticion_s=0)
    cfg = {"borrado": dict({"sondeo_s": 0, "backoff_base_s": 1, "backoff_max_s": 4, "tope_reintentos": tope, "alerta_desde": 2}, **cfgb)}
    odoo, origen = OdooFalso(ordenes), OrigenFalso(existentes)
    b = borrados.Borrador(db, cfg, al, "http://x", "http://y", "k", "condo", post=odoo.post, delete=origen.delete)
    return b, db, al, odoo, origen


def hasta_cerrar(b, t0=1000.0, pasos=30):
    t = t0
    for _ in range(pasos):
        b.paso(t)
        t += 5
    return t


class TestRefs(unittest.TestCase):
    def test_lista_blanca(self):
        ok, mal = borrados.refs_validas("1731.234-abc, ../control/estado x/y %2e%2e a\r\nb 1..2 ñu")
        self.assertEqual(ok, ["1731.234-abc", "a", "b"])
        self.assertEqual(sorted(mal), sorted(["../control/estado", "x/y", "%2e%2e", "1..2", "ñu"]))

    def test_vacio_y_enormes(self):
        self.assertEqual(borrados.refs_validas(""), ([], []))
        self.assertEqual(borrados.refs_validas(None), ([], []))
        ok, mal = borrados.refs_validas("a" * 65)
        self.assertEqual((ok, len(mal)), ([], 1))


class TestBorrados(unittest.TestCase):
    def test_camino_feliz_libro_y_un_solo_marcado(self):
        b, db, al, odoo, origen = montaje([orden(1, "e1"), orden(2, "e2", "archivada")], {"e1", "e2"})
        hasta_cerrar(b)
        self.assertEqual(origen.existentes, set())
        self.assertEqual(sorted(odoo.marcas), [(1, "ejecutada"), (2, "ejecutada")])      # una sola vez por orden
        self.assertEqual(db.con.execute("SELECT COUNT(*) FROM borrado_orden").fetchone()[0], 0)
        libro = {r["frigate_id"]: r for r in db.libro()}
        self.assertEqual(libro["e1"]["resultado"], "ejecutada")
        self.assertEqual((libro["e1"]["orden_id"], libro["e1"]["incidencia_id"], libro["e1"]["estado_final"]), (1, 7, "descartada"))
        self.assertEqual(libro["e2"]["estado_final"], "archivada_sin_revisar")
        self.assertGreater(libro["e1"]["fecha"], 0)
        self.assertEqual(al.activas(), {})

    def test_404_ya_inexistente_se_anota_aparte(self):
        b, db, al, odoo, origen = montaje([orden(1, "gone")], set())
        hasta_cerrar(b)
        self.assertEqual(odoo.marcas, [(1, "ejecutada")])
        self.assertEqual([r["resultado"] for r in db.libro()], ["ya_inexistente"])
        self.assertEqual(db.contador("borrados_ya_inexistente"), 1)

    def test_origen_rechaza_hay_reintento_y_alerta_y_luego_se_borra(self):
        b, db, al, odoo, origen = montaje([orden(1, "e1")], {"e1"}, tope=5)
        origen.rechazos = 2
        hasta_cerrar(b)
        self.assertEqual(len(origen.llamadas), 3)                    # 2 rechazos + 1 exito
        self.assertEqual(odoo.marcas, [(1, "ejecutada")])
        self.assertEqual(db.contador("borrados_reintentos"), 2)
        self.assertTrue(any("borrado_reintentando_1" in a for a in [x["codigo"] for x in json.load(open(al.ruta))["alertas"]]))

    def test_rechazo_persistente_llega_a_fallida_una_sola_vez_con_alerta(self):
        b, db, al, odoo, origen = montaje([orden(1, "e1")], {"e1"}, tope=3)
        origen.rechazos, origen.codigo = -1, 403                     # rechazo explicito (D3: los 5xx y la red ya no agotan el tope)
        hasta_cerrar(b)
        self.assertEqual(odoo.marcas, [(1, "fallida")])
        self.assertEqual(len(origen.llamadas), 3)
        self.assertEqual(origen.existentes, {"e1"})                  # el original NO se borro
        self.assertIn("borrado_fallido_1", al.activas())
        self.assertEqual([r["resultado"] for r in db.libro()], ["fallida"])
        self.assertEqual(db.libro(reaplicables=True), [])            # una fallida no se reaplica al restaurar

    def test_frigate_inaccesible_no_agota_el_tope_y_se_ejecuta_al_volver(self):
        """D3: error de red hacia Frigate (codigo 0): la orden espera aunque supere el tope y se ejecuta cuando Frigate vuelve."""
        b, db, al, odoo, origen = montaje([orden(1, "e1")], {"e1"}, tope=3)
        origen.rechazos, origen.codigo = -1, 0
        hasta_cerrar(b, pasos=40)
        self.assertGreater(len(origen.llamadas), 3)                  # mas intentos que el tope
        self.assertEqual(odoo.marcas, [])                            # sigue pendiente: no se marco fallida
        self.assertNotIn("borrado_fallido_1", al.activas())
        self.assertIn("borrado_reintentando_1", al.activas())
        self.assertIn("borrado_atascado_1", al.activas())            # superado el tope: alerta critica, pero sigue pendiente
        origen.rechazos = 0                                          # Frigate vuelve
        hasta_cerrar(b, t0=5000.0, pasos=10)
        self.assertEqual(odoo.marcas, [(1, "ejecutada")])
        self.assertEqual(origen.existentes, set())

    def test_frigate_arrancando_5xx_no_agota_el_tope(self):
        """D3: un reinicio de Frigate devuelve 500/503 durante ~90 s: la orden espera y se ejecuta (antes quedaba `fallida` por el tope)."""
        for cod in (500, 503):
            b, db, al, odoo, origen = montaje([orden(1, "e1")], {"e1"}, tope=3)
            origen.rechazos, origen.codigo = -1, cod
            hasta_cerrar(b, pasos=40)
            self.assertEqual(odoo.marcas, [], cod)
            origen.rechazos = 0
            hasta_cerrar(b, t0=5000.0, pasos=10)
            self.assertEqual(odoo.marcas, [(1, "ejecutada")], cod)

    def test_odoo_caido_al_marcar_no_repite_delete_ni_duplica_marcado(self):
        b, db, al, odoo, origen = montaje([orden(1, "e1")], {"e1"})
        b.paso(1000.0)                                               # sondea y borra; el marcado ya salio -> cierra
        # reiniciamos el caso: Odoo cae justo despues del DELETE
        b2, db2, al2, odoo2, origen2 = montaje([orden(1, "e1")], {"e1"})
        b2._sondea()
        odoo2.caido = True
        b2.paso(1000.0)                                              # DELETE hecho, marcado falla (red)
        self.assertEqual(origen2.llamadas, ["e1"])
        self.assertEqual(db2.con.execute("SELECT resultado FROM borrado_orden").fetchone()[0], "ejecutada")
        odoo2.caido = False
        hasta_cerrar(b2, 1010.0)
        self.assertEqual(origen2.llamadas, ["e1"])                   # no se repitio el DELETE
        self.assertEqual(odoo2.marcas, [(1, "ejecutada")])

    def test_kill_9_entre_delete_y_marcado_se_cierra_con_404(self):
        d = tempfile.mkdtemp()
        ruta = os.path.join(d, "c.db")
        b, db, al, odoo, origen = montaje([orden(1, "e1")], {"e1"}, ruta=ruta)
        b._sondea()
        origen.delete("e1")                                          # el DELETE ocurrio y el proceso murio antes de anotar nada
        b2, db2, al2, odoo2, origen2 = montaje([orden(1, "e1")], set(), ruta=ruta)
        hasta_cerrar(b2)
        self.assertEqual(odoo2.marcas, [(1, "ejecutada")])
        self.assertEqual([r["resultado"] for r in db2.libro()], ["ya_inexistente"])

    def test_reinicio_retoma_la_orden_en_curso(self):
        d = tempfile.mkdtemp()
        ruta = os.path.join(d, "c.db")
        b, db, al, odoo, origen = montaje([orden(1, "e1")], {"e1"}, ruta=ruta, tope=5)
        origen.rechazos = 1
        b.paso(1000.0)                                               # un rechazo: queda en borrado_orden con intentos=1
        self.assertEqual(db.con.execute("SELECT intentos FROM borrado_orden").fetchone()[0], 1)
        b2, db2, al2, odoo2, origen2 = montaje([orden(1, "e1")], {"e1"}, ruta=ruta, tope=5)
        hasta_cerrar(b2, 1002.0)
        self.assertEqual(odoo2.marcas, [(1, "ejecutada")])
        self.assertEqual(origen2.existentes, set())

    def test_evidencia_ref_maliciosa_no_llega_al_origen(self):
        b, db, al, odoo, origen = montaje([orden(1, "../control/reiniciar,%2e%2e,ok1\r\nX-Evil:1")], {"ok1"})
        hasta_cerrar(b)
        self.assertEqual(origen.llamadas, ["ok1"])
        self.assertEqual(db.contador("borrado_ref_rechazada"), 3)
        self.assertEqual(odoo.marcas, [(1, "ejecutada")])

    def test_ref_toda_invalida_cierra_sin_borrar(self):
        b, db, al, odoo, origen = montaje([orden(1, "../x")], set())
        hasta_cerrar(b)
        self.assertEqual(origen.llamadas, [])
        self.assertEqual(odoo.marcas, [(1, "fallida")])      # H4: no se afirma un borrado que no hubo
        self.assertIn("borrado_fallido_1", al.activas())

    def test_varias_referencias_una_sola_marca(self):
        b, db, al, odoo, origen = montaje([orden(1, "a,b,c")], {"a", "b", "c"})
        hasta_cerrar(b)
        self.assertEqual(odoo.marcas, [(1, "ejecutada")])
        self.assertEqual(sorted(r["frigate_id"] for r in db.libro()), ["a", "b", "c"])

    def test_listar_404_del_stub_o_red_no_alertan(self):
        b, db, al, odoo, origen = montaje([], set())
        odoo.codigo_listar = 404
        hasta_cerrar(b, pasos=5)
        odoo.codigo_listar, odoo.caido = 200, True
        hasta_cerrar(b, pasos=5)
        self.assertEqual(al.activas(), {})
        self.assertEqual(db.con.execute("SELECT COUNT(*) FROM actividades").fetchone()[0], 0)

    def test_ordenes_invalidas_se_ignoran(self):
        b, db, al, odoo, origen = montaje([], set())
        odoo.post = lambda m, me, a: (200, [{"id": True, "evidencia_ref": "x"}, {"id": "1"}, "basura", {"id": 5, "evidencia_ref": "ok"}])
        b._post_f = odoo.post
        b._sondea()
        self.assertEqual([r["orden_id"] for r in db.con.execute("SELECT orden_id FROM borrado_orden")], [5])


class Odoo422(OdooFalso):
    """Odoo responde 422 (UserError) a marcar_resultado: la orden ya esta en un estado final que el conector no conocia."""
    def post(self, modelo, metodo, args):
        if metodo == "marcar_resultado":
            self.marcas.append((args["orden_id"], args["resultado"]))
            self.ordenes[args["orden_id"]]["estado"] = "ejecutada"       # en Odoo ya esta cerrada: no vuelve a salir en listar_pendientes
            return 422, {"message": "la orden ya esta ejecutada: no se cambia"}
        return super().post(modelo, metodo, args)


class TestCorreccionC(unittest.TestCase):
    """Fase 3, correccion del bloque C (H2, H3, H4, H6 del auditor adversarial)."""

    def test_h2_422_en_marcar_es_estado_final_sin_bucle_y_con_alerta(self):
        b, db, al, odoo, origen = montaje([orden(1, "e1")], {"e1"})
        odoo422 = Odoo422([orden(1, "e1")])
        b._post_f = odoo422.post
        hasta_cerrar(b, pasos=40)
        self.assertEqual(db.con.execute("SELECT COUNT(*) FROM borrado_orden").fetchone()[0], 0, "la fila no queda abierta")
        self.assertEqual(odoo422.marcas, [(1, "ejecutada")], "una sola peticion de marcado, sin bucle")
        self.assertEqual(origen.llamadas, ["e1"])
        self.assertIn("borrado_estado_final_1", al.activas())

    def test_h6_la_alerta_reintentando_se_resuelve_al_ejecutarse(self):
        b, db, al, odoo, origen = montaje([orden(1, "e1")], {"e1"}, tope=6)
        origen.rechazos = 3
        hasta_cerrar(b)
        self.assertEqual(odoo.marcas, [(1, "ejecutada")])
        self.assertEqual(al.activas(), {}, "alertas espurias: %s" % list(al.activas()))

    def test_h4_sin_referencia_valida_no_se_marca_ejecutada(self):
        for ref in ("../x", "", None, "a\x00b/c"):
            b, db, al, odoo, origen = montaje([orden(1, ref)], set())
            hasta_cerrar(b)
            self.assertEqual(origen.llamadas, [], ref)
            self.assertEqual(odoo.marcas, [(1, "fallida")], "orden sin referencia valida: %r" % (ref,))
            self.assertIn("borrado_fallido_1", al.activas(), ref)

    def test_h3_lista_blanca_con_salto_de_linea_final(self):
        for mal in ("abc\n", "abc\r\n", "abc\n\n", "\nabc"):
            self.assertIsNone(borrados.ID_VALIDO.match(mal), repr(mal))
            self.assertIsNone(borrados.ID_VALIDO.fullmatch(mal), repr(mal))
        self.assertIsNotNone(borrados.ID_VALIDO.match("1731.234-abc"))

    def test_h3_misma_lista_blanca_en_conector_controlador_y_odoo(self):
        import re
        from conector_condo import clip_api
        nucleo = "[A-Za-z0-9][A-Za-z0-9._-]{0,63}"
        self.assertIn(nucleo, borrados.ID_VALIDO.pattern)
        self.assertEqual(clip_api.ID_CLIP.pattern, nucleo)
        # En el MVP distribuido el modulo de Odoo vive en el repo hermano `oficina` (../oficina junto a este repo) o en la ruta de ODOO_MODULO_DIR.
        aqui = os.path.dirname(os.path.abspath(__file__))
        raiz = os.environ.get("ODOO_MODULO_DIR") or os.path.join(aqui, "..", "..", "..", "oficina", "servicios", "odoo", "addons", "condo_incidencias")
        raiz = os.path.join(raiz, "models")
        if not os.path.isfile(os.path.join(raiz, "orden_borrado.py")):
            self.skipTest("no se encuentra el repo hermano oficina (defina ODOO_MODULO_DIR): contrato de la lista blanca no verificable aqui")
        fuente = open(os.path.join(raiz, "orden_borrado.py"), encoding="utf-8").read()
        m = re.search(r"ID_VALIDO = re\.compile\(r\"([^\"]+)\"\)", fuente)
        self.assertIsNotNone(m)
        self.assertIn(nucleo, m.group(1))
        self.assertTrue(m.group(1).endswith("\\Z"), "el patron de Odoo debe terminar en \\Z")
        self.assertIn(".fullmatch(", fuente, "orden_borrado.py debe usar fullmatch")
        self.assertNotIn(".match(", fuente.replace("ID_VALIDO.fullmatch", ""))


class TestHttpReal(unittest.TestCase):
    """_delete y _post contra un servidor HTTP real en proceso (cabeceras, cuerpo y codigos)."""
    def test_delete_y_post(self):
        vistos = []

        class H(http.server.BaseHTTPRequestHandler):
            def do_DELETE(self):
                vistos.append(("DELETE", self.path))
                c = 200 if self.path.endswith("/ok") else 404
                self.send_response(c)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_POST(self):
                n = int(self.headers["Content-Length"])
                vistos.append(("POST", self.path, self.headers["Authorization"], json.loads(self.rfile.read(n))))
                r = b"[]"
                self.send_response(200)
                self.send_header("Content-Length", str(len(r)))
                self.end_headers()
                self.wfile.write(r)

            def log_message(self, *a):
                pass
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            url = "http://127.0.0.1:%d" % srv.server_port
            d = tempfile.mkdtemp()
            db = almacen.Almacen(os.path.join(d, "c.db"))
            b = borrados.Borrador(db, {}, alertas.Alertas(db, os.path.join(d, "a.json")), url, url, "k", "condo")
            self.assertEqual(b._delete("ok"), 200)
            self.assertEqual(b._delete("no"), 404)
            self.assertEqual(b._post("condo.orden_borrado", "listar_pendientes", {}), (200, []))
            self.assertEqual(vistos[0], ("DELETE", "/api/events/ok"))
            self.assertEqual(vistos[2][1:], ("/json/2/condo.orden_borrado/listar_pendientes", "bearer k", {}))
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertEqual(b._delete("x"), 0)                          # servidor cerrado: error de red -> 0


if __name__ == "__main__":
    unittest.main()
