"""T6.5 (repeticion): un objeto del que el conector solo ve el `end` (el `new` y los `update` se perdieron con el broker caido) no puede quedar
cerrado sin incidencia ni tapado ante la reconciliacion (defecto «b190»). Reproduce el hueco de MQTT sobre ESC-24 con reloj virtual."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "evaluacion"))
import ayuda  # noqa: E402
import repro_b190  # noqa: E402


class FinSinInicio(unittest.TestCase):
    def test_solo_end_con_zonas_emite_incidencia(self):
        """El objeto de 7 s en zona fuera de horario, del que solo llega el `end`, genera su incidencia."""
        esc = ayuda.escenarios()["ESC-02"]
        msgs = ayuda.escenario.mensajes(esc, "2031-05-01", "x-")
        fin = msgs[-1][1]
        self.assertEqual(fin["type"], "end")
        fin["after"]["start_time"] = fin["after"]["end_time"] - 6.0
        db, mot, rel = ayuda.nuevo()
        rel.t = fin["after"]["frame_time"]
        mot.mensaje(fin, rel.t)
        self.assertEqual(len(db.con.execute("SELECT 1 FROM cola WHERE tipo='creacion'").fetchall()), 1)

    def test_solo_end_sin_zonas_no_tapa_al_objeto(self):
        esc = ayuda.escenarios()["ESC-02"]
        fin = ayuda.escenario.mensajes(esc, "2031-05-01", "x-")[-1][1]
        fin["after"]["current_zones"], fin["after"]["entered_zones"] = [], []
        db, mot, rel = ayuda.nuevo()
        mot.mensaje(fin, fin["after"]["frame_time"])
        self.assertIsNone(db.con.execute("SELECT 1 FROM procesados WHERE id=?", (fin["after"]["id"],)).fetchone())

    def test_rafaga_con_hueco_mqtt_no_pierde_objetos(self):
        """ESC-24 con el simulador desconectado de 15 a 45 s (lo que se midio en T6.5): 0 perdidas tras la reconciliacion."""
        perdidas, solo_end = repro_b190.corre(15.0, 45.0, verbose=False)
        print("  T6.5 repeticion: %d objetos solo-end, %d perdidos tras reconciliar" % (len(solo_end), len(perdidas)))
        self.assertGreater(len(solo_end), 0)
        self.assertEqual(perdidas, [])


if __name__ == "__main__":
    unittest.main()
