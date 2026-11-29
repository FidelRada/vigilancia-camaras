"""Reloj de la fuente: sigue el `frame_time` de los mensajes y avanza con el reloj monotono entre mensajes.

Asi un objeto quieto sin mensajes nuevos sigue envejeciendo (H3) y la hora local sale de la fuente, no del anfitrion.
RelojVirtual es el reloj inyectable de las pruebas.
"""
import time


class Reloj:
    def __init__(self):
        self._ft, self._m = time.time(), time.monotonic()

    def ancla(self, frame_time):
        self._ft, self._m = float(frame_time), time.monotonic()
        return self._ft

    def ahora(self):
        return self._ft + (time.monotonic() - self._m)


class RelojVirtual:
    def __init__(self, t=0.0):
        self.t = t

    def ancla(self, frame_time):
        self.t = float(frame_time)
        return self.t

    def ahora(self):
        return self.t
