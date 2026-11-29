"""T3.4 (lado conector): copia del clip a Odoo al confirmar. Sondeo, descarga acotada, limite (rechazo o recorte), sha256,
reintento, reanudacion tras kill -9 y, sobre todo, que el conector NUNCA borra el original (lo borra la orden que crea Odoo). Sin Docker."""
import base64
import hashlib
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import ayuda  # noqa: E402,F401
from conector_condo import alertas, almacen, copia  # noqa: E402

MB = 1024 * 1024
CLIP = b"CLIP-SINTETICO-SIMULADOR" * 100


class OdooFalso:
    """condo.incidencia.listar_confirmadas_sin_copia / recibir_clip con la regla de Odoo: solo confirmada y una sola vez."""
    def __init__(self, items):
        self.pendientes = {i["id"]: dict(i) for i in items}
        self.recibidos, self.llamadas, self.caido, self.codigo_recibir = [], [], False, None
        self.marcadas = []

    def post(self, modelo, metodo, args):
        self.llamadas.append(metodo)
        if self.caido:
            raise OSError("odoo caido")
        assert modelo == "condo.incidencia"
        if metodo == "listar_confirmadas_sin_copia":
            return 200, list(self.pendientes.values())
        if metodo == "marcar_copia_irrecuperable":
            self.marcadas.append((args["incidencia_id"], args["motivo"]))
            self.pendientes.pop(args["incidencia_id"], None)       # Odoo deja de listarla
            return 200, True
        assert metodo == "recibir_clip"
        v = args["vals"]
        if self.codigo_recibir:
            return self.codigo_recibir, {}
        if v["incidencia_id"] not in self.pendientes:
            return 400, {"message": "la incidencia ya tiene clip"}
        self.recibidos.append(v)
        del self.pendientes[v["incidencia_id"]]
        return 200, True


class OrigenFalso:
    def __init__(self, clips):
        self.clips, self.pedidos = dict(clips), []

    def get(self, fid, max_bytes):
        """Devuelve (codigo, bytes) como `_descarga`: lee a lo sumo max_bytes + 1."""
        self.pedidos.append(fid)
        if fid not in self.clips:
            return 404, b""
        return 200, self.clips[fid][:max_bytes + 1]


def item(i, fid):
    return {"id": i, "frigate_id": fid}


def montaje(items, clips, ruta=None, **cfgc):
    d = tempfile.mkdtemp()
    db = almacen.Almacen(ruta or os.path.join(d, "c.db"))
    al = alertas.Alertas(db, os.path.join(d, "a.json"), antirrepeticion_s=0)
    cfg = {"entrega": {"clip_max_mb": 25},
           "copia": dict({"sondeo_s": 0, "backoff_base_s": 1, "backoff_max_s": 4, "tope_reintentos": 3, "alerta_desde": 2}, **cfgc)}
    odoo, origen = OdooFalso(items), OrigenFalso(clips)
    c = copia.Copiador(db, cfg, al, "http://x", "http://y", "k", "condo", post=odoo.post, get=origen.get)
    return c, db, al, odoo, origen, d


def corre(c, pasos=30, t0=1000.0):
    t = t0
    for _ in range(pasos):
        c.paso(t)
        t += 5
    return t


class TestIds(unittest.TestCase):
    def test_lista_blanca(self):
        for ok in ("1731.234-abc", "a", "A_b-1.x"):
            self.assertTrue(copia.id_valido(ok), ok)
        for mal in ("../control/estado", "a/b", "%2e%2e", "a\n", "a\r\nX:1", "a..b", ".a", "a" * 65, "", None, 5, "ñu", "a b", "a?b"):
            self.assertFalse(copia.id_valido(mal), repr(mal))


class TestCopia(unittest.TestCase):
    def test_camino_feliz_sha256_y_sin_borrar_original(self):
        c, db, al, odoo, origen, _ = montaje([item(7, "e1")], {"e1": CLIP})
        corre(c)
        self.assertEqual(len(odoo.recibidos), 1)
        v = odoo.recibidos[0]
        self.assertEqual(base64.b64decode(v["datos"]), CLIP)
        self.assertEqual(v["sha256"], hashlib.sha256(CLIP).hexdigest())
        self.assertEqual((v["incidencia_id"], v["frigate_id"], v["tamano"], v["recortado"]), (7, "e1", len(CLIP), False))
        self.assertEqual(origen.pedidos, ["e1"])
        # el conector no tiene ninguna via para borrar el original
        self.assertFalse(hasattr(c, "_delete_f") or hasattr(c, "_borra"))
        self.assertNotIn("DELETE", open(copia.__file__, encoding="utf-8").read())

    def test_no_reenvia_lo_ya_enviado(self):
        c, db, al, odoo, origen, _ = montaje([item(7, "e1")], {"e1": CLIP})
        corre(c)
        corre(c, t0=5000.0)
        self.assertEqual(len(odoo.recibidos), 1)
        self.assertEqual(origen.pedidos, ["e1"])

    def test_id_malicioso_no_se_descarga(self):
        malos = ["../control/estado", "a/../../control", "%2e%2e", "e1\r\nX: 1", "e1?x=1", "x" * 70, "a b"]
        c, db, al, odoo, origen, _ = montaje([item(i + 1, m) for i, m in enumerate(malos)] + [item(99, "e1")], {"e1": CLIP})
        corre(c)
        self.assertEqual(origen.pedidos, ["e1"], "se pidio al origen un id no validado")
        self.assertEqual([v["frigate_id"] for v in odoo.recibidos], ["e1"])

    def test_entradas_invalidas_del_listado(self):
        basura = [{"id": True, "frigate_id": "e1"}, {"id": -3, "frigate_id": "e1"}, {"id": "7", "frigate_id": "e1"}, {"id": 0, "frigate_id": "e1"},
                  {"frigate_id": "e1"}, {"id": 5}, {"id": 6, "frigate_id": ["e1"]}, "x", None, 4]
        c, db, al, odoo, origen, _ = montaje([], {"e1": CLIP})
        odoo.pendientes = {i: b for i, b in enumerate(basura)}
        corre(c, 6)
        self.assertEqual((origen.pedidos, odoo.recibidos), ([], []))

    def test_listado_que_no_es_lista_o_codigo_distinto(self):
        c, db, al, odoo, origen, _ = montaje([item(7, "e1")], {"e1": CLIP})
        odoo.post_orig = odoo.post
        odoo.post = lambda m, me, a: (404, {})
        c._post_f = odoo.post
        corre(c, 5)
        self.assertEqual(origen.pedidos, [])

    def test_sobre_el_limite_se_rechaza_con_aviso_y_no_se_reintenta(self):
        grande = b"z" * (2 * MB + 1)
        c, db, al, odoo, origen, _ = montaje([item(7, "e1")], {"e1": grande})
        c.max_bytes = 2 * MB
        corre(c, 20)
        self.assertEqual(odoo.recibidos, [])
        self.assertEqual(origen.pedidos, ["e1"], "descargo de nuevo un clip ya rechazado")
        self.assertIn("copia_rechazada_7", al.activas())
        self.assertEqual(db.contador("copias_rechazadas"), 1)
        self.assertNotIn("recibir_clip", odoo.llamadas)     # Odoo ni se entera: no cae

    def test_sobre_el_limite_se_recorta_si_se_configura(self):
        grande = b"z" * (2 * MB + 500)
        c, db, al, odoo, origen, _ = montaje([item(7, "e1")], {"e1": grande}, sobre_limite="recortar")
        c.max_bytes = 2 * MB
        corre(c)
        v = odoo.recibidos[0]
        self.assertEqual((v["tamano"], v["recortado"]), (2 * MB, True))
        self.assertEqual(base64.b64decode(v["datos"]), grande[:2 * MB])
        self.assertEqual(v["sha256"], hashlib.sha256(grande[:2 * MB]).hexdigest())
        self.assertIn("copia_recortada_7", al.activas())

    def test_justo_en_el_limite_no_se_recorta(self):
        exacto = b"q" * (2 * MB)
        c, db, al, odoo, origen, _ = montaje([item(7, "e1")], {"e1": exacto})
        c.max_bytes = 2 * MB
        corre(c)
        self.assertEqual((odoo.recibidos[0]["recortado"], odoo.recibidos[0]["tamano"]), (False, 2 * MB))

    def test_valor_de_sobre_limite_desconocido_rechaza(self):
        c, *_ = montaje([], {}, sobre_limite="ignorar")
        self.assertEqual(c.sobre_limite, "rechazar")

    def test_odoo_caido_reintenta_y_luego_envia(self):
        c, db, al, odoo, origen, _ = montaje([item(7, "e1")], {"e1": CLIP})
        odoo.caido = True
        corre(c, 6)
        self.assertEqual(odoo.recibidos, [])
        odoo.caido = False
        corre(c, 30, t0=5000.0)
        self.assertEqual(len(odoo.recibidos), 1)

    def test_5xx_al_enviar_reintenta_con_retroceso_y_alerta(self):
        c, db, al, odoo, origen, _ = montaje([item(7, "e1")], {"e1": CLIP})
        odoo.codigo_recibir = 503
        corre(c, 10)
        self.assertGreaterEqual(db.contador("copias_reintentos"), 2)
        self.assertIn("copia_reintentando_7", al.activas())
        odoo.codigo_recibir = None
        corre(c, 40, t0=9000.0)
        self.assertEqual(len(odoo.recibidos), 1)
        self.assertNotIn("copia_reintentando_7", al.activas())

    def test_400_de_odoo_cierra_sin_reintentar(self):
        c, db, al, odoo, origen, _ = montaje([item(7, "e1")], {"e1": CLIP})
        odoo.codigo_recibir = 400
        corre(c, 20)
        self.assertEqual(odoo.llamadas.count("recibir_clip"), 1)

    def test_origen_404_reintenta_y_luego_alerta_sin_enviar(self):
        c, db, al, odoo, origen, _ = montaje([item(7, "e1")], {})
        corre(c, 30)
        self.assertEqual(odoo.recibidos, [])
        self.assertIn("copia_sin_clip_7", al.activas())
        self.assertLessEqual(len(origen.pedidos), 3)

    def test_kill_9_entre_descarga_y_envio_no_duplica(self):
        d = tempfile.mkdtemp()
        ruta = os.path.join(d, "c.db")
        c, db, al, odoo, origen, _ = montaje([item(7, "e1")], {"e1": CLIP}, ruta=ruta)
        odoo.codigo_recibir = 503
        c.paso(1000.0)                                     # descargo y no pudo enviar: el estado queda en SQLite
        del c, db
        db2 = almacen.Almacen(ruta)
        al2 = alertas.Alertas(db2, os.path.join(d, "a2.json"), antirrepeticion_s=0)
        odoo.codigo_recibir = None
        c2 = copia.Copiador(db2, {"entrega": {"clip_max_mb": 25}, "copia": {"sondeo_s": 0, "backoff_base_s": 1}}, al2, "http://x", "http://y",
                            "k", "condo", post=odoo.post, get=origen.get)
        corre(c2, 10, t0=2000.0)
        self.assertEqual(len(odoo.recibidos), 1)

    def test_kill_9_tras_enviar_antes_de_anotar_odoo_rechaza_el_duplicado(self):
        # Odoo ya tiene el clip pero el conector no alcanzo a anotarlo: vuelve a enviar y Odoo responde 400 -> se cierra
        c, db, al, odoo, origen, _ = montaje([item(7, "e1")], {"e1": CLIP})
        corre(c)
        db.con.execute("DELETE FROM copia_estado")           # simula el estado perdido
        odoo.pendientes[7] = item(7, "e1")                   # y Odoo (por fallo de la lista) aun lo lista
        odoo_antes = len(odoo.recibidos)
        odoo.codigo_recibir = 400
        corre(c, 10, t0=7000.0)
        self.assertEqual(len(odoo.recibidos), odoo_antes)

    def test_el_hilo_no_muere_con_excepciones(self):
        c, db, al, odoo, origen, _ = montaje([item(7, "e1")], {"e1": CLIP})
        c._post_f = lambda *a: (_ for _ in ()).throw(RuntimeError("boom"))
        with self.assertRaises(RuntimeError):
            c.paso(1.0)
        c.parar()
        c.run()                                              # con la parada ya activa termina sin lanzar


if __name__ == "__main__":
    unittest.main()
