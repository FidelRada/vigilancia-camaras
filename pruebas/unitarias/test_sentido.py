"""T4.2: logica de sentido (orden de primera aparicion de cada zona, ventana de 10 s, destino en current_zones).

`hypothesis` NO esta instalado (python3 -c 'import hypothesis' falla) y la regla del proyecto es no instalar nada nuevo: las propiedades se
comprueban con generacion aleatoria propia de la biblioteca estandar (`random.Random` con semilla fija: reproducible; se imprime la semilla).
Cubren entrada, salida, ventana vencida, una sola zona, rebote, invarianza ante el desplazamiento del tiempo y reenvio de los mismos mensajes."""
import json
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import ayuda  # noqa: E402
from conector_condo import accesos_cfg  # noqa: E402
from conector_condo.sentido import Sentido  # noqa: E402

SEMILLA = 20261126
N = 300                        # casos por propiedad
EXT, INT = "acceso_exterior", "acceso_interior"
VENTANA = 10.0


class DbMemoria:
    """Doble en memoria de las tres operaciones del almacen que usa Sentido (meta, pon_meta, contar): las propiedades corren cientos de
    casos y SQLite con fsync por escritura las haria lentas. El comportamiento contra el almacen real lo cubre `test_estado_sobrevive_a_reinicio`."""

    def __init__(self):
        self.m, self.c = {}, {}

    def meta(self, k, defecto=None):
        return json.loads(self.m[k]) if k in self.m else defecto

    def pon_meta(self, k, v):
        self.m[k] = json.dumps(v)

    def contar(self, nombre, n=1):
        self.c[nombre] = self.c.get(nombre, 0) + n


def nuevo(real=False):
    db = ayuda.nuevo()[0] if real else DbMemoria()
    return Sentido(accesos_cfg.valida(ayuda.cfg_base()), db), db


def corre(obs, extra=VENTANA + 5, sentido=None):
    """obs = [(t, oid, zonas, fin)] de una persona en cam1. Devuelve los registros emitidos tras avanzar el reloj."""
    s, db = (sentido, None) if sentido else nuevo()
    listos = []
    obs = sorted(obs, key=lambda o: o[0])
    for o in obs:                                  # el reloj avanza a la hora de cada mensaje (ordenado por hora; empates en el orden dado)
        s.observa("cam1", o[4] if len(o) > 4 else "person", o[1], o[2], o[0], fin=o[3])
        listos += s.tick(o[0])
    t = obs[-1][0]
    while t <= obs[-1][0] + extra:                 # y luego se deja correr hasta pasar la ventana
        t += 0.5
        listos += s.tick(t)
    return listos


def cruce(t0, brecha, z1, z2, dur=2.0, ids=2, oid="a"):
    """Origen en z1 desde t0 (dur s) y destino en z2 `brecha` s despues de la primera aparicion en z1. ids=1: el mismo objeto cambia de zona."""
    if ids == 1:
        return [(t0, oid, [z1], False), (t0 + brecha, oid, [z2], False), (t0 + brecha + dur, oid, [z2], True)]
    return [(t0, oid + "1", [z1], False), (t0 + dur, oid + "1", [z1], True),
            (t0 + brecha, oid + "2", [z2], False), (t0 + brecha + dur, oid + "2", [z2], True)]


class T42Sentido(unittest.TestCase):
    def test_entrada_y_salida_exactas(self):
        for ids in (1, 2):
            r = corre(cruce(100, 4, EXT, INT, ids=ids))
            self.assertEqual([x["sentido"] for x in r], ["entrada"], "ids=%d" % ids)
            self.assertEqual(r[0]["t"], 104)                    # la hora del registro es la de aparicion en el destino
            r = corre(cruce(100, 4, INT, EXT, ids=ids))
            self.assertEqual([x["sentido"] for x in r], ["salida"])
        print("  T4.2 entrada (exterior->interior) y salida (interior->exterior), con un id y con dos ids: un registro cada una")

    def test_frontera_de_la_ventana(self):
        antes = [len(corre(cruce(0, b, EXT, INT, ids=2))) for b in (9.999, 10.0)]
        despues = [len(corre(cruce(0, b, EXT, INT, ids=2))) for b in (10.001, 11.0)]
        self.assertEqual((antes, despues), ([1, 1], [0, 0]))
        print("  T4.2 frontera: 9,999 s y 10,0 s -> 1 registro; 10,001 s y 11 s -> 0")

    def test_una_sola_zona_nunca_registra(self):
        for z in (EXT, INT):
            self.assertEqual(corre([(0, "a", [z], False), (3, "a", [z], False), (30, "a", [z], True)]), [])
        print("  T4.2 una sola zona (exterior o interior): 0 registros")

    def test_sin_zona_de_acceso_no_registra(self):
        self.assertEqual(corre([(0, "a", ["piscina"], False), (3, "b", [], False)]), [])

    def test_empate_de_aparicion_no_tiene_orden(self):
        self.assertEqual(corre([(0, "a", [EXT, INT], False), (5, "a", [EXT, INT], True)]), [])
        self.assertEqual(corre([(0, "a", [EXT], False), (0, "b", [INT], False)]), [])
        print("  T4.2 aparicion simultanea en las dos zonas: sin orden, 0 registros")

    def test_rebote_no_registra(self):
        # mismo objeto: exterior -> interior -> exterior dentro de la ventana
        r = corre([(0, "a", [EXT], False), (3, "a", [INT], False), (6, "a", [EXT], False), (9, "a", [EXT], True)])
        self.assertEqual(r, [])
        # dos ids: p1 exterior, p1b interior (termina), p1c exterior (como ESC-21)
        r = corre([(0, "p1", [EXT], False), (3, "p1", [EXT], True), (3, "p1b", [INT], False), (5, "p1b", [INT], True),
                   (5, "p1c", [EXT], False), (8, "p1c", [EXT], True)])
        self.assertEqual(r, [])
        print("  T4.2 rebote (vuelve a la zona de origen): 0 registros, con un id y con tres ids")

    def test_el_destino_debe_seguir_siendo_current_zones(self):
        # llega a interior y luego sale a ninguna zona de acceso: la ultima zona de acceso sigue siendo interior -> cuenta
        r = corre([(0, "a", [EXT], False), (3, "a", [INT], False), (6, "a", [], False), (9, "a", [], True)])
        self.assertEqual(len(r), 1)

    def test_otra_etiqueta_no_se_mezcla(self):
        r = corre([(0, "a", [EXT], False, "person"), (2, "a", [EXT], True, "person"), (4, "b", [INT], False, "car"), (6, "b", [INT], True, "car")])
        self.assertEqual(r, [])
        r = corre([(0, "a", [EXT], False, "car"), (2, "a", [EXT], True, "car"), (4, "b", [INT], False, "car"), (6, "b", [INT], True, "car")])
        self.assertEqual(len(r), 1)

    def test_dos_cruces_opuestos_simultaneos(self):
        obs = cruce(0, 3, EXT, INT, oid="pa") + cruce(0, 3, INT, EXT, oid="pb")
        r = corre(obs)
        self.assertEqual(sorted(x["sentido"] for x in r), ["entrada", "salida"])
        print("  T4.2 dos cruces opuestos simultaneos con ids distintos: 1 entrada y 1 salida")

    def test_reversa_dos_cruces_separados(self):
        obs = cruce(0, 3, EXT, INT, oid="pa") + cruce(40, 3, INT, EXT, oid="pb")
        self.assertEqual([x["sentido"] for x in corre(obs)], ["entrada", "salida"])

    def test_la_hora_la_pone_frame_time_no_la_recepcion(self):
        """El tiempo es el de `observa` (frame_time): reloj de recepcion adelantado o atrasado no cambia el registro."""
        s, _ = nuevo()
        s.observa("cam1", "person", "a", [EXT], 1000.0)
        s.observa("cam1", "person", "a", [INT], 1004.0)
        self.assertEqual(s.tick(500.0), [])                       # el reloj de la maquina no manda
        self.assertEqual(s.tick(1013.0), [])
        r = s.tick(1014.0)
        self.assertEqual([(x["t"], x["sentido"]) for x in r], [(1004.0, "entrada")])

    def test_estado_sobrevive_a_reinicio(self):
        s, db = nuevo(real=True)
        s.observa("cam1", "person", "a", [EXT], 0.0)
        s.observa("cam1", "person", "a", [INT], 3.0)
        s2 = Sentido(accesos_cfg.valida(ayuda.cfg_base()), db)    # otro objeto sobre el mismo almacen = reinicio
        self.assertEqual([x["sentido"] for x in s2.tick(13.0)], ["entrada"])
        self.assertEqual(s2.tick(30.0), [])                        # y no se emite dos veces


def desfasa(obs, d):
    return [(t + d, o, z, f) for (t, o, z, f) in obs]


class T4CCorreccion(unittest.TestCase):
    """Correccion de la Fase 4 (revision/fase4_adv.md): O-1 desfase en cruces opuestos, O-2 clave con instante, O-3 origen que sigue visto."""

    def test_o1_dos_cruces_opuestos_con_el_mismo_id_y_desfase_dan_entrada_y_salida(self):
        for d in (0.1, 0.5, 1.0, 2.5, 3.0):
            for primero in ("entra", "sale"):
                a = cruce(0, 3, EXT, INT, oid="pa", ids=1)
                b = desfasa(cruce(0, 3, INT, EXT, oid="pb", ids=1), d)
                obs = a + b if primero == "entra" else desfasa(a, d) + cruce(0, 3, INT, EXT, oid="pb", ids=1)
                r = corre(obs)
                self.assertEqual(sorted(x["sentido"] for x in r), ["entrada", "salida"], (d, primero))
                self.assertEqual(len({x["clave"] for x in r}), 2)
        print("  T4C O-1 mismo id por cruce, desfase 0,1 a 3 s, en los dos ordenes: 1 entrada y 1 salida")

    def test_o1_ids_distintos_por_zona_con_desfase_limite_documentado(self):
        """Con un id distinto por zona y desfase no hay forma de saber quien es quien (ambiguedad fisica): se documenta el resultado real."""
        res = {}
        for d in (0.0, 0.5, 2.0):
            s, db = nuevo()
            r = corre(cruce(0, 3, EXT, INT, oid="pa") + desfasa(cruce(0, 3, INT, EXT, oid="pb"), d), sentido=s)
            res[d] = (sorted(x["sentido"] for x in r), db.c.get("accesos_cancelados", 0))
        print("  T4C O-1 ids distintos por zona (desfase -> registros, cancelados):", res)
        self.assertEqual(res[0.0][0], ["entrada", "salida"])                # el empate exacto sigue funcionando
        self.assertEqual(res[0.5], ([], 2))                                  # LIMITE declarado: con desfase corto se pierden ambos
        self.assertEqual(res[2.0], (["entrada", "salida"], 0))              # con 2 s los ids ya no se solapan en la ventana y cada cruce es el suyo

    def test_o2_el_mismo_id_que_entra_vuelve_y_entra_otra_vez_da_dos_registros(self):
        obs = ([(t, "a", [EXT], False) for t in (0, 1, 2)] + [(t, "a", [INT], False) for t in range(3, 20)]      # un mensaje por segundo
               + [(t, "a", [EXT], False) for t in range(20, 25)] + [(t, "a", [INT], False) for t in range(25, 40)] + [(40, "a", [INT], True)])
        r = corre(obs, extra=30)
        self.assertEqual([x["sentido"] for x in r], ["entrada", "entrada"])
        self.assertEqual(len({x["clave"] for x in r}), 2, [x["clave"] for x in r])
        print("  T4C O-2 mismo id entra, vuelve y entra: 2 registros con claves distintas")

    def test_o2_el_reenvio_del_mismo_cruce_conserva_la_misma_clave(self):
        base = cruce(100.25, 4, EXT, INT, ids=1)
        k1 = {x["clave"] for x in corre(base)}
        k2 = {x["clave"] for x in corre(base + base + base)}        # QoS 1 reentrega
        s, _ = nuevo(real=True)                                     # y tras un reinicio con el mismo estado
        for o in base:
            s.observa("cam1", "person", o[1], o[2], o[0], fin=o[3])
        s2 = Sentido(accesos_cfg.valida(ayuda.cfg_base()), s.db)
        k3 = {x["clave"] for x in s2.tick(200.0)}
        self.assertEqual((len(k1), k1, k2), (1, k1, k1))
        self.assertEqual(k3, k1)
        print("  T4C O-2 reenvio y reinicio del mismo cruce: misma clave (%s)" % sorted(k1)[0])

    def test_o3_origen_que_sigue_visto_en_su_zona_cancela_el_cruce(self):
        """M4 (quitar «el origen sigue visto en su zona» en tick) emitiria una entrada aqui."""
        s, db = nuevo()
        r = corre([(0, "a", [EXT], False), (3, "b", [INT], False), (5, "a", [EXT], False), (9, "a", [EXT], False),
                   (12, "b", [INT], False), (14, "b", [INT], True), (15, "a", [EXT], True)], sentido=s)
        self.assertEqual(r, [])
        self.assertEqual(db.c.get("accesos_cancelados"), 1)
        print("  T4C O-3 origen visto otra vez en su zona: 0 registros y accesos_cancelados=1")

    def test_r2_camara_sin_zonas_de_acceso_o_fuera_de_zona_no_abre_tramo(self):
        s, db = nuevo()
        for i in range(500):
            s.observa("cam_patio", "person", "x%d" % i, ["acceso_exterior"], 1000.0 + i)       # camara sin zonas de acceso
            s.observa("cam1", "person", "y%d" % i, ["piscina"], 1000.0 + i)                     # camara de acceso, pero fuera de sus zonas
            s.observa("cam1", "person", "z%d" % i, [], 1000.0 + i)
        self.assertEqual(s.estado(), {"tramos": 0, "cadenas": 0})
        self.assertEqual(len(json.dumps(db.m["sentido"])) if "sentido" in db.m else 0, 0)
        print("  T4C R-2 1500 ids fuera de zonas de acceso: 0 tramos en el estado")

    def test_r2_el_estado_tiene_tope_y_el_coste_por_mensaje_queda_acotado(self):
        cfg = ayuda.cfg_base()
        cfg["accesos"]["max_tramos"] = 100
        s = Sentido(accesos_cfg.valida(cfg), DbMemoria())
        tam = []
        for i in range(3000):                                                    # inundacion de ids distintos en una zona de acceso
            s.observa("cam1", "person", "f%d" % i, [EXT], 1000.0 + i * 0.01)
            if i % 500 == 499:
                tam.append(len(s.db.m["sentido"]))
        self.assertLessEqual(s.estado()["tramos"], 100)
        self.assertLessEqual(max(tam), 1.3 * min(tam), tam)                      # el tamano del estado (y su coste) no crece con los mensajes
        self.assertGreater(s.db.c.get("accesos_tramos_podados", 0), 2800)
        print("  T4C R-2 3000 ids con tope 100: tamano del estado en bytes cada 500 mensajes: %s, %d podados" % (tam, s.db.c["accesos_tramos_podados"]))

    def test_r2_la_poda_no_toca_tramos_de_una_cadena_abierta(self):
        cfg = ayuda.cfg_base()
        cfg["accesos"]["max_tramos"] = 50
        s = Sentido(accesos_cfg.valida(cfg), DbMemoria())
        s.observa("cam1", "person", "origen", [EXT], 0.0)
        s.observa("cam1", "person", "destino", [INT], 3.0)
        for i in range(400):
            s.observa("cam1", "person", "r%d" % i, [EXT], 3.5 + i * 0.001)
        self.assertTrue({"origen", "destino"} <= set(s._carga()["tramos"]))      # siguen en el estado: forman parte de una cadena abierta
        self.assertEqual([x["sentido"] for x in s.tick(13.5)], ["entrada"])
        print("  T4C R-2 la poda respeta los tramos de una cadena abierta: el cruce se emite igual")


class T42Propiedades(unittest.TestCase):
    """Propiedades con generacion aleatoria propia (sin hypothesis)."""

    @classmethod
    def setUpClass(cls):
        print("  T4.2 propiedades: random.Random(%d), %d casos por propiedad (hypothesis no esta instalado; no se instala nada)" % (SEMILLA, N))

    def rnd(self, nombre):
        return random.Random("%d-%s" % (SEMILLA, nombre))

    def test_p1_cruce_dentro_de_ventana_da_exactamente_un_registro_con_el_sentido_del_orden(self):
        r = self.rnd("p1")
        for _ in range(N):
            t0, b, ids = r.uniform(0, 5000), r.uniform(0.05, VENTANA), r.choice((1, 2))
            z1, z2 = r.choice(((EXT, INT), (INT, EXT)))
            dur = r.uniform(0.5, 6)
            got = corre(cruce(t0, b, z1, z2, dur=min(dur, b) if ids == 2 else dur, ids=ids))
            self.assertEqual(len(got), 1, (t0, b, ids, z1, dur))
            self.assertEqual(got[0]["sentido"], "entrada" if z1 == EXT else "salida")
            self.assertAlmostEqual(got[0]["t"], t0 + b, places=6)

    def test_p2_fuera_de_ventana_ninguno(self):
        r = self.rnd("p2")
        for _ in range(N):
            t0, b, ids = r.uniform(0, 5000), r.uniform(VENTANA + 0.01, 120), r.choice((1, 2))
            z1, z2 = r.choice(((EXT, INT), (INT, EXT)))
            self.assertEqual(corre(cruce(t0, b, z1, z2, dur=2.0, ids=ids)), [], (t0, b, ids))

    def test_p3_una_sola_zona_ninguno(self):
        r = self.rnd("p3")
        for _ in range(N):
            z = r.choice((EXT, INT))
            n = r.randint(1, 8)
            ts = sorted(r.uniform(0, 200) for _ in range(n))
            obs = [(t, "a%d" % r.randint(0, 2), [z], False) for t in ts] + [(ts[-1] + 1, "a0", [z], True)]
            self.assertEqual(corre(obs), [], obs)

    def test_p4_invariante_al_desplazamiento_del_tiempo(self):
        r = self.rnd("p4")
        for _ in range(N // 3):
            b, ids = r.uniform(0.1, 14), r.choice((1, 2))
            z1, z2 = r.choice(((EXT, INT), (INT, EXT)))
            base = corre(cruce(0, b, z1, z2, ids=ids))
            desp = r.uniform(1, 1e6)
            moved = corre(cruce(desp, b, z1, z2, ids=ids))
            self.assertEqual([x["sentido"] for x in base], [x["sentido"] for x in moved])

    def test_p5_reenviar_los_mismos_mensajes_no_duplica(self):
        r = self.rnd("p5")
        for _ in range(N // 3):
            ids = r.choice((1, 2))
            b = r.uniform(0.1, VENTANA)
            obs = cruce(0, b, EXT, INT, ids=ids, dur=min(2.0, b))
            veces = r.randint(2, 4)
            dup = [(t, o, z, f) for (t, o, z, f) in obs for _ in range(veces)]       # QoS 1 reentrega cada mensaje justo despues
            self.assertEqual(len(corre(dup)), 1)

    def test_p6_rebote_en_ventana_ninguno(self):
        r = self.rnd("p6")
        for _ in range(N):
            b1 = r.uniform(0.2, 4)
            b2 = b1 + r.uniform(0.2, 4)
            z1, z2 = r.choice(((EXT, INT), (INT, EXT)))
            obs = [(0, "a", [z1], False), (b1, "a", [z2], False), (b2, "a", [z1], False), (b2 + 1, "a", [z1], True)]
            self.assertEqual(corre(obs), [], (b1, b2, z1))

    def test_p7_el_orden_de_llegada_de_mensajes_iguales_en_t_no_cambia_el_resultado(self):
        """Dos cruces independientes (camara y etiqueta distintas) mezclados en cualquier orden dan los mismos registros."""
        r = self.rnd("p7")
        for _ in range(N // 3):
            b1, b2 = r.uniform(0.5, 9), r.uniform(0.5, 9)
            a = cruce(0, b1, EXT, INT, oid="pa", dur=min(2.0, b1))
            c = [(t, o, z, f, "car") for (t, o, z, f) in cruce(0, b2, INT, EXT, oid="ca", dur=min(2.0, b2))]
            todo = [x if len(x) == 5 else x + ("person",) for x in a] + c
            r.shuffle(todo)
            got = sorted(x["sentido"] for x in corre(todo))
            self.assertEqual(got, ["entrada", "salida"])


class T42ConMotor(unittest.TestCase):
    def test_los_escenarios_16_a_22_por_el_motor(self):
        """Smoke del enganche motor + sentido: lo detallado de los escenarios esta en test_escenarios_acceso (T4.4)."""
        esc = ayuda.escenarios()
        r = ayuda.corre(esc["ESC-16"], cola_extra=15)
        self.assertEqual([f["tipo"] for f in r["filas"]], ["acceso"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
