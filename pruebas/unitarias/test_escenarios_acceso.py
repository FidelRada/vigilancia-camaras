"""T4.4: escenarios de frontera del registro de accesos. Cada escenario con verdad de terreno (`esperado.accesos` y `esperado.sentidos`)
produce el registro esperado o ninguno, con reloj virtual y el motor real. Categorias del plan: entrada, salida, cruce incompleto,
rebote, dos objetos simultaneos y reversa (todo contra el simulador: no es video real)."""
import copy
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import ayuda  # noqa: E402

ESC = ayuda.escenarios()
CATEGORIAS = {
    "entrada": ["ESC-16", "ESC-18", "ESC-33"],
    "salida": ["ESC-17"],
    "cruce incompleto": ["ESC-19", "ESC-20"],
    "rebote": ["ESC-21"],
    "dos objetos simultaneos": ["ESC-22", "ESC-22B", "ESC-22C"],
    "reversa": ["ESC-34"],
}
# Limite declarado (LIMITES.md, O-1): con un id distinto por zona y un desfase menor de 2 s se pierden ambos cruces. Se fija lo MEDIDO.
LIMITE_OBSERVADO = {"ESC-22C": []}
TODOS = sorted({e for v in CATEGORIAS.values() for e in v})


def observado(esc):
    r = ayuda.corre(esc, cola_extra=15)
    filas = [f for f in r["filas"] if f["tipo"] == "acceso"]
    return sorted(json.loads(f["cuerpo"])["sentido"] for f in filas), [f["tipo"] for f in r["filas"] if f["tipo"] != "acceso"]


class T44Escenarios(unittest.TestCase):
    def test_hay_un_escenario_por_categoria_y_todos_tienen_verdad_de_terreno(self):
        for cat, ids in CATEGORIAS.items():
            self.assertTrue(ids, cat)
            for i in ids:
                self.assertIn(i, ESC)
                e = ESC[i]["esperado"]
                self.assertEqual(e["incidencias"], 0, i)
                self.assertEqual(e["accesos"], len(e["sentidos"]), i)

    def test_cada_escenario_produce_el_registro_esperado_o_ninguno(self):
        tabla = []
        for i in TODOS:
            sent, otros = observado(ESC[i])
            esp = ESC[i]["esperado"]["sentidos"]
            tabla.append("%-7s esperado=%-20s observado=%-20s %s" % (i, esp, sent, ESC[i]["descripcion"][:60]))
            self.assertEqual(sent, LIMITE_OBSERVADO.get(i, esp), i)
            self.assertEqual(otros, [], "%s creo algo distinto de un acceso" % i)
        print("  T4.4 escenario esperado observado\n    " + "\n    ".join(tabla))

    def test_la_prueba_distingue_(self):
        """Prueba de la prueba: si se quita el evento de aparicion en el destino de ESC-16 ya no hay registro, y si se mueve a 11 s tampoco."""
        e = copy.deepcopy(ESC["ESC-16"])
        self.assertEqual(observado(e)[0], ["entrada"])
        sin_destino = copy.deepcopy(e)
        sin_destino["eventos"] = [x for x in sin_destino["eventos"] if x["id"] != "p1b"]
        self.assertEqual(observado(sin_destino)[0], [])
        tarde = copy.deepcopy(e)
        for x in tarde["eventos"]:
            if x["id"] == "p1b":
                x["t"] += 8                       # 3 s + 8 s = 11 s entre la primera aparicion de cada zona
        self.assertEqual(observado(tarde)[0], [])

    def test_ruido_de_otras_normas_no_interfiere(self):
        """Un cruce completo junto a un perro en el jardin: el registro sale y la incidencia de la norma 2 tambien, cada una por su via."""
        e = copy.deepcopy(ESC["ESC-16"])
        perro = copy.deepcopy(ESC["ESC-05"])
        e["eventos"] = sorted(e["eventos"] + [x for x in perro["eventos"]], key=lambda x: x["t"])
        r = ayuda.corre(e, cola_extra=15)
        tipos = sorted(f["tipo"] for f in r["filas"] if f["tipo"] in ("acceso", "creacion"))
        self.assertEqual(tipos, ["acceso", "creacion"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
