"""Cliente MQTT 3.1.1 minimo con la libreria estandar (sin paho-mqtt: no hay descargas en el MVP).

Soporta CONNECT (usuario/clave, sesion persistente), PUBLISH QoS 0/1, SUBSCRIBE QoS 0/1 y PINGREQ.
Una sola conexion, un hilo lector. Suficiente para el simulador y el conector; no es una libreria general.
"""
import socket
import struct
import threading
import time

CONNECT, CONNACK, PUBLISH, PUBACK, SUBSCRIBE, SUBACK, PINGREQ, PINGRESP, DISCONNECT = 1, 2, 3, 4, 8, 9, 12, 13, 14


class MQTTError(Exception):
    def __init__(self, msg, codigo=None):
        super().__init__(msg)
        self.codigo = codigo


def _long(n):
    out = bytearray()
    while True:
        b = n % 128
        n //= 128
        out.append(b | (128 if n else 0))
        if not n:
            return bytes(out)


def _cad(s):
    b = s.encode() if isinstance(s, str) else s
    return struct.pack(">H", len(b)) + b


class Cliente:
    def __init__(self, host, port, client_id, usuario=None, clave=None, sesion_persistente=False,
                 keepalive=30, al_mensaje=None, al_conectar=None, al_desconectar=None):
        self.host, self.port, self.client_id = host, port, client_id
        self.usuario, self.clave = usuario, clave
        self.limpia = not sesion_persistente
        self.keepalive = keepalive
        self.al_mensaje, self.al_conectar, self.al_desconectar = al_mensaje, al_conectar, al_desconectar
        self._s = None
        self._cerrojo = threading.Lock()
        self._pid = 0
        self._acks = {}
        self._ultimo_envio = time.monotonic()
        self._detener = threading.Event()
        self._subs = []
        self.conectado = threading.Event()
        self.sesion_previa = False

    # ---- bajo nivel ----
    def _enviar(self, tipo, flags, cuerpo=b""):
        with self._cerrojo:
            self._s.sendall(bytes([(tipo << 4) | flags]) + _long(len(cuerpo)) + cuerpo)
            self._ultimo_envio = time.monotonic()

    def _leer(self, n):
        buf = b""
        while len(buf) < n:
            d = self._s.recv(n - len(buf))
            if not d:
                raise MQTTError("conexion cerrada por el broker")
            buf += d
        return buf

    def _paquete(self):
        cab = self._leer(1)[0]
        mult, n = 1, 0
        while True:
            b = self._leer(1)[0]
            n += (b & 127) * mult
            if not b & 128:
                break
            mult *= 128
        return cab >> 4, cab & 15, self._leer(n) if n else b""

    def _nuevo_pid(self):
        self._pid = self._pid % 65535 + 1
        return self._pid

    # ---- conexion ----
    def conectar(self, espera=10):
        s = socket.create_connection((self.host, self.port), timeout=espera)
        s.settimeout(self.keepalive / 2 + 1)
        self._s = s
        flags = (2 if self.limpia else 0) | (0x80 if self.usuario else 0) | (0x40 if self.clave else 0)
        cuerpo = _cad("MQTT") + bytes([4, flags]) + struct.pack(">H", self.keepalive) + _cad(self.client_id)
        if self.usuario:
            cuerpo += _cad(self.usuario)
        if self.clave:
            cuerpo += _cad(self.clave)
        self._enviar(CONNECT, 0, cuerpo)
        tipo, _, cu = self._paquete()
        if tipo != CONNACK or len(cu) < 2:
            raise MQTTError("respuesta inesperada al CONNECT")
        if cu[1] != 0:
            raise MQTTError("CONNECT rechazado, codigo %d" % cu[1], cu[1])
        self.sesion_previa = bool(cu[0] & 1)
        self.conectado.set()

    def suscribir(self, tema, qos=1):
        self._subs.append((tema, qos))
        if self.conectado.is_set():
            self._suscribir_uno(tema, qos)

    def _suscribir_uno(self, tema, qos):
        pid = self._nuevo_pid()
        self._enviar(SUBSCRIBE, 2, struct.pack(">H", pid) + _cad(tema) + bytes([qos]))

    def publicar(self, tema, payload, qos=0, retener=False, espera_ack=5):
        if isinstance(payload, str):
            payload = payload.encode()
        flags = (qos << 1) | (1 if retener else 0)
        cuerpo = _cad(tema)
        ev = None
        if qos:
            pid = self._nuevo_pid()
            cuerpo += struct.pack(">H", pid)
            ev = self._acks[pid] = threading.Event()
        self._enviar(PUBLISH, flags, cuerpo + payload)
        if ev and not ev.wait(espera_ack):
            raise MQTTError("sin PUBACK")

    # ---- bucle ----
    def _bucle_lectura(self):
        while not self._detener.is_set():
            # El broker corta a los 1,5 x keepalive sin paquetes DEL CLIENTE: se cuenta lo enviado, no lo recibido.
            if time.monotonic() - self._ultimo_envio > self.keepalive / 2:
                self._enviar(PINGREQ, 0)
            try:
                tipo, flags, cu = self._paquete()
            except socket.timeout:
                continue
            except OSError:
                if self._detener.is_set():
                    return
                raise
            if tipo == PUBLISH:
                n = struct.unpack(">H", cu[:2])[0]
                tema = cu[2:2 + n].decode()
                pos = 2 + n
                qos = (flags >> 1) & 3
                pid = None
                if qos:
                    pid = struct.unpack(">H", cu[pos:pos + 2])[0]
                    pos += 2
                if self.al_mensaje:
                    self.al_mensaje(tema, cu[pos:], qos, bool(flags & 1), bool(flags & 8))  # si lanza, no hay PUBACK
                if qos == 1:
                    self._enviar(PUBACK, 0, struct.pack(">H", pid))
            elif tipo == PUBACK:
                ev = self._acks.pop(struct.unpack(">H", cu[:2])[0], None)
                if ev:
                    ev.set()

    def lectura_en_segundo_plano(self):
        """Arranca el hilo lector (necesario para recibir PUBACK y mensajes) sobre una conexion ya abierta."""
        t = threading.Thread(target=self._bucle_lectura, daemon=True)
        t.start()
        return t

    def correr_siempre(self, espera_max=15):
        """Conecta, suscribe y lee; ante cualquier fallo reconecta con retroceso. Bloquea."""
        retroceso = 1
        while not self._detener.is_set():
            try:
                self.conectar()
                for tema, qos in self._subs:
                    self._suscribir_uno(tema, qos)
                retroceso = 1
                if self.al_conectar:
                    self.al_conectar(self)
                self._bucle_lectura()
            except Exception as e:  # noqa: BLE001 - se informa y se reintenta
                self.conectado.clear()
                if self.al_desconectar:
                    self.al_desconectar(self, e)
                try:
                    self._s.close()
                except Exception:  # noqa: BLE001
                    pass
                self._detener.wait(retroceso)
                retroceso = min(retroceso * 2, espera_max)

    def parar(self):
        self._detener.set()
        try:
            self._enviar(DISCONNECT, 0)
            self._s.close()
        except Exception:  # noqa: BLE001
            pass
