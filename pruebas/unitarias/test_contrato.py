import os
import sys
import unittest

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(RAIZ, "servicios", "conector"))
from conector_condo import contrato  # noqa: E402

EJ = os.path.join(RAIZ, "servicios", "conector", "ejemplos")


class TestContrato(unittest.TestCase):
    def test_validos(self):
        for f in sorted(os.listdir(os.path.join(EJ, "validos"))):
            with self.subTest(f):
                with open(os.path.join(EJ, "validos", f), "rb") as fh:
                    m = contrato.valida(fh.read())
                self.assertIn(m["type"], contrato.TIPOS)

    def test_invalidos_con_motivo(self):
        n = 0
        for f in sorted(os.listdir(os.path.join(EJ, "invalidos"))):
            with self.subTest(f):
                with self.assertRaises(contrato.Rechazo) as cm:
                    contrato.valida(open(os.path.join(EJ, "invalidos", f), "rb").read())
                self.assertTrue(cm.exception.motivo)
                if f.startswith("falta_") and f != "falta_after.json":
                    self.assertEqual(cm.exception.motivo, "falta_after." + f[6:-5])
                print("  rechazado %-28s motivo=%s" % (f, cm.exception.motivo))
                n += 1
        self.assertGreaterEqual(n, 15)


if __name__ == "__main__":
    unittest.main(verbosity=2)
