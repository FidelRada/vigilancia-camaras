"""T4.1: zonas exterior/interior por camara en reglas.yaml. La configuracion carga y rechaza dos zonas no contiguas declaradas como par."""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import ayuda  # noqa: E402
from conector_condo import accesos_cfg  # noqa: E402


def zona(camara, nombre, tipo, par, limita):
    return {"camara": camara, "nombre": nombre, "tipo": tipo, "par": par, "limita_con": limita}


def cfg_ok():
    return copy.deepcopy(ayuda.cfg_base())


class T41Config(unittest.TestCase):
    def test_reglas_yaml_real_carga_y_declara_el_par(self):
        a = accesos_cfg.valida(cfg_ok())
        print("  T4.1 reglas.yaml: ventana %s s, etiquetas %s, zonas %s" % (a["ventana_s"], sorted(a["etiquetas"]), sorted(a["zonas"])))
        self.assertEqual(a["ventana_s"], 10)
        self.assertEqual(a["zonas"][("cam1", "acceso_exterior")]["tipo"], "exterior")
        self.assertEqual(a["zonas"][("cam1", "acceso_interior")]["par"], "acceso_exterior")
        self.assertFalse(a["sub_label"])             # operacion normal: sin sub_label

    def rechaza(self, cfg, fragmento):
        with self.assertRaises(accesos_cfg.ConfigAccesos) as e:
            accesos_cfg.valida(cfg)
        print("  T4.1 rechazada (%s): %s" % (fragmento, e.exception))
        self.assertIn(fragmento, str(e.exception))

    def test_r1_sub_label_true_exige_el_perfil_core(self):
        c = cfg_ok()
        c["accesos"]["sub_label"] = True
        self.rechaza(c, "solo se acepta con config/prueba.yaml")        # sin prueba.yaml no se acepta
        c["_prueba"] = True
        self.assertTrue(accesos_cfg.valida(c)["sub_label"])             # con prueba.yaml (perfil core) si
        c = cfg_ok()
        c["accesos"]["sub_label"] = False
        self.assertFalse(accesos_cfg.valida(c)["sub_label"])
        # y por la carga real: reglas.yaml con true sin prueba.yaml no arranca; con prueba.yaml si
        import tempfile
        from conector_condo import config
        with tempfile.TemporaryDirectory() as d:
            reglas = os.path.join(d, "reglas.yaml")
            txt = open(os.path.join(ayuda.RAIZ, "servicios", "conector", "config", "reglas.yaml"), encoding="utf-8").read()
            open(reglas, "w", encoding="utf-8").write(txt.replace("  sub_label: false ", "  sub_label: true "))
            with self.assertRaises(accesos_cfg.ConfigAccesos):
                config.carga(reglas, os.path.join(d, "no_existe.yaml"))
            prueba = os.path.join(d, "prueba.yaml")
            open(prueba, "w", encoding="utf-8").write("silencio_available_s: 25\n")
            self.assertTrue(config.carga(reglas, prueba)["accesos"]["sub_label"])
        print("  T4C R-1 sub_label: true sin prueba.yaml se rechaza; con prueba.yaml (perfil core) se acepta")

    def test_par_no_contiguo_se_rechaza(self):
        c = cfg_ok()
        for z in c["accesos"]["zonas"]:
            z["limita_con"] = []                       # declaradas como par pero sin contiguidad
        self.rechaza(c, "no son contiguas")

    def test_contiguidad_en_un_solo_sentido_se_rechaza(self):
        c = cfg_ok()
        c["accesos"]["zonas"][0]["limita_con"] = []
        self.rechaza(c, "no son contiguas")

    def test_par_con_zona_inexistente_o_de_otra_camara(self):
        c = cfg_ok()
        c["accesos"]["zonas"][0]["par"] = "no_existe"
        self.rechaza(c, "no esta declarada")
        c = cfg_ok()
        c["accesos"]["zonas"][1]["camara"] = "cam2"
        self.rechaza(c, "no esta declarada")

    def test_par_no_reciproco(self):
        c = cfg_ok()
        c["accesos"]["zonas"] += [zona("cam1", "otra", "interior", "acceso_exterior", ["acceso_exterior"])]
        c["accesos"]["zonas"][0]["limita_con"].append("otra")
        self.rechaza(c, "reciproc")

    def test_mismo_tipo_no_forma_par(self):
        c = cfg_ok()
        c["accesos"]["zonas"][1]["tipo"] = "exterior"
        self.rechaza(c, "tipos opuestos")

    def test_tipo_invalido_y_nombres_repetidos(self):
        c = cfg_ok()
        c["accesos"]["zonas"][0]["tipo"] = "lateral"
        self.rechaza(c, "tipo")
        c = cfg_ok()
        c["accesos"]["zonas"].append(dict(c["accesos"]["zonas"][0]))
        self.rechaza(c, "repetida")

    def test_zona_de_acceso_no_puede_ser_zona_de_norma(self):
        c = cfg_ok()
        c["reglas"][0]["zona"] = "acceso_exterior"
        self.rechaza(c, "norma")

    def test_ventana_y_etiquetas_invalidas(self):
        for k, v, frag in (("ventana_s", 0, "ventana_s"), ("ventana_s", 999, "ventana_s"), ("ventana_s", "diez", "ventana_s"),
                           ("etiquetas", [], "etiquetas"), ("etiquetas", ["dragon"], "etiquetas"), ("sub_label", "si", "sub_label")):
            c = cfg_ok()
            c["accesos"][k] = v
            self.rechaza(c, frag)

    def test_sin_bloque_accesos_queda_desactivado(self):
        c = cfg_ok()
        del c["accesos"]
        self.assertIsNone(accesos_cfg.valida(c))

    def test_el_motor_no_arranca_con_configuracion_invalida(self):
        c = cfg_ok()
        c["accesos"]["zonas"][0]["limita_con"] = []
        with self.assertRaises(accesos_cfg.ConfigAccesos):
            ayuda.nuevo(c)


if __name__ == "__main__":
    unittest.main(verbosity=2)
