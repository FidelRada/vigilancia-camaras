"""T6.2 y T6.3: el script de medidas reproduce el resultado de un conjunto sintetico con resultado conocido (autoprueba)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "evaluacion"))
import reglas_accesos  # noqa: E402


class TestEvaluacion(unittest.TestCase):
    def test_autoprueba_reproduce_lo_esperado(self):
        mal, _, _ = reglas_accesos.autoprueba()
        self.assertEqual(mal, [])

    def test_la_prueba_detecta_un_script_roto(self):
        original = reglas_accesos.TOL
        try:
            reglas_accesos.empareja.__defaults__ = (1.0,)       # tolerancia de 1 s en lugar de 5 s: debe fallar
            mal, _, _ = reglas_accesos.autoprueba()
            self.assertTrue(mal)
        finally:
            reglas_accesos.empareja.__defaults__ = (original,)


if __name__ == "__main__":
    unittest.main()
