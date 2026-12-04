#!/usr/bin/env python3
"""Verificacion de politica (T0.8). Lee la CONFIGURACION y la compara con devsecops/politica/politica.yaml.
Uso: check_policy.py [--raiz DIR]   Codigo 0 = cumple; 1 = incumple (mensajes claros por incumplimiento).
Verifica la configuracion, no la operacion real."""
import argparse
import math
import re
import sys
from datetime import date
from pathlib import Path

import yaml


def cargar(ruta):
    with open(ruta, encoding="utf-8") as f:
        return yaml.safe_load(f)


NUM_ESTRICTO = re.compile(r"[0-9]{1,12}(\.[0-9]{1,12})?")   # solo decimales ASCII (I1): sin signo, exponente, '_', digitos de otros alfabetos


def decimal_estricto(valor):
    """float si `valor` es un decimal ASCII (espacios al inicio o al final tolerados); None si no (texto, '+720', '1e3', '1_0', arabes)."""
    if isinstance(valor, bool):
        return None
    t = str(valor).strip(" ")
    return float(t) if NUM_ESTRICTO.fullmatch(t) else None


VAR = re.compile(r"\$\{[A-Za-z_][A-Za-z0-9_]*(?::?-([^}]*))?\}")
SECRETO_NOMBRE = re.compile(r"(PASS(WORD)?|API_?KEY|TOKEN|SECRET|CLAVE)", re.I)


def expande(texto):
    """Sustituye ${VAR:-defecto} por el defecto (o '' si no lo tiene): la politica se evalua sobre los valores por defecto del compose."""
    return VAR.sub(lambda m: m.group(1) or "", str(texto))


def puerto_publicado(p):
    """(ip, host, contenedor) de un puerto '[ip:]host:cont[/proto]' ya expandido (o un dict largo de Compose)."""
    if isinstance(p, dict):
        return str(p.get("host_ip", "")), str(p.get("published", "")), str(p.get("target", ""))
    partes = expande(p).split(":")
    cont = partes[-1].split("/")[0]
    if len(partes) == 3:
        return partes[0], partes[1], cont
    if len(partes) == 2:
        return "", partes[0], cont
    return "", "", cont


def archivos_compose(raiz: Path):
    return [r for r in [raiz / "compose.yaml"] + sorted(raiz.glob("compose.demo*.yaml")) if r.exists()]


def verifica_compose(raiz: Path, politica: dict):
    """Reglas del MVP distribuido (lado camaras): solo proxy_cam publica; frigate, mosquitto y conector sin `ports`; imagenes por digest;
    redes internas; solo el conector y proxy_cam en la red de enlace; secretos por archivo; el conector habla HTTPS con la oficina."""
    err = []
    pol = politica["distribuido"]
    rutas = archivos_compose(raiz)
    if not rutas or rutas[0].name != "compose.yaml":
        return ["[compose] falta compose.yaml en la raiz del repo"]
    base = cargar(rutas[0])
    servicios = {}
    for r in rutas:
        for nombre, svc in ((cargar(r) or {}).get("services") or {}).items():
            servicios.setdefault(nombre, []).append((r.name, svc or {}))
    for nombre, versiones in servicios.items():
        for archivo, svc in versiones:
            img = str(svc.get("image", ""))
            if img:
                etiqueta = img.split("@")[0].split("/")[-1]
                if img.endswith(":latest") or ":" not in etiqueta:
                    err.append(f"[compose] {nombre}: imagen '{img}' sin etiqueta fija o con 'latest' (RNF-27)")
                if "@sha256:" not in img and "build" not in svc:
                    err.append(f"[compose] {nombre}: imagen '{img}' sin digest sha256 (imagenes fijadas por digest) (RNF-27)")
            if svc.get("privileged") not in (None, False):
                err.append(f"[compose] {nombre}: privileged no permitido (RNF-18)")
            if svc.get("network_mode") not in (None, "none"):
                err.append(f"[compose] {nombre}: network_mode '{svc.get('network_mode')}' no permitido (RNF-17)")
            ports = svc.get("ports") or []
            if ports and nombre in pol["sin_puertos"]:
                err.append(f"[compose] {nombre}: no puede tener `ports` (Frigate 5000, MQTT 1883 y conector 8000 nunca se publican) (RNF-18)")
            if ports and nombre != pol["unico_publicador"]:
                err.append(f"[compose] {nombre}: publica puertos; en este repo solo {pol['unico_publicador']} publica (RNF-18)")
            for p in ports:
                ip, host, cont = puerto_publicado(p)
                if ip != politica["host_ip_obligatoria"]:
                    err.append(f"[compose] {nombre}: puerto '{p}' no esta ligado por defecto a {politica['host_ip_obligatoria']} (en modo lan lo cambia solo "
                               "scripts/enlace.sh, con una IP concreta) (RNF-18)")
                if host.isdigit() and int(host) in politica["puertos_host_prohibidos"]:
                    err.append(f"[compose] {nombre}: puerto de host {host} publicado, prohibido por la politica (RNF-18)")
                if cont in ("5000", "8971", "8554", "1935", "8000", "1883"):
                    err.append(f"[compose] {nombre}: puerto de contenedor {cont} publicado ('{p}') (RNF-18)")
            # secretos solo por archivo: ninguna variable de entorno con nombre de secreto y un valor literal
            env = svc.get("environment") or {}
            pares = list(env.items()) if isinstance(env, dict) else [tuple((str(e).split("=", 1) + [""])[:2]) for e in env]
            for k, v in pares:
                if SECRETO_NOMBRE.search(str(k)) and str(v).strip() and not str(k).endswith("_FILE") and not str(v).startswith("/run/secrets/"):
                    err.append(f"[compose] {nombre}: la variable {k} lleva un valor literal; los secretos van por archivo en secrets/ (RNF-20)")
    # se publica exactamente un puerto: el de proxy_cam
    pub = [(n, p) for n, vs in servicios.items() for _, s in vs for p in (s.get("ports") or [])]
    if len(pub) != 1 or pub[0][0] != pol["unico_publicador"]:
        err.append(f"[compose] debe publicarse exactamente un puerto y ser el de {pol['unico_publicador']} (hay {len(pub)}: {[n for n, _ in pub]})")
    # redes
    redes = base.get("networks") or {}
    for rn in ("cam", "core"):
        if rn in redes and not (isinstance(redes[rn], dict) and redes[rn].get("internal") is True):
            err.append(f"[compose] la red '{rn}' debe tener internal: true (sin salida a Internet; RNF-17)")
    enl = redes.get("enlace")
    if not isinstance(enl, dict) or enl.get("external") is not True or enl.get("internal") is True:
        err.append("[compose] la red 'enlace' debe ser externa (la crea scripts/perfil.sh) y NO internal: es la salida hacia la oficina")
    for nombre, versiones in servicios.items():
        for _, svc in versiones:
            rs = svc.get("networks") or {}
            nombres = list(rs.keys()) if isinstance(rs, dict) else list(rs)
            if "enlace" in nombres and nombre not in pol["en_enlace"]:
                err.append(f"[compose] {nombre}: no puede estar en la red de enlace (solo {pol['en_enlace']}) (RNF-17)")
            if "edge" in nombres:
                err.append(f"[compose] {nombre}: la red edge no existe en este repo (RNF-17)")
    for req in pol["en_enlace"]:
        rs = (servicios.get(req) or [("", {})])[0][1].get("networks") or {}
        if "enlace" not in (list(rs.keys()) if isinstance(rs, dict) else list(rs)):
            err.append(f"[compose] {req} debe estar en la red de enlace")
    # secretos por archivo dentro de ./secrets
    for nombre, d in (base.get("secrets") or {}).items():
        f = str((d or {}).get("file", ""))
        if not f.startswith("./secrets/") or (d or {}).get("environment"):
            err.append(f"[compose] el secreto '{nombre}' debe ser un archivo de ./secrets/ (RNF-20)")
    # el conector habla HTTPS con la oficina y verifica con la CA de la oficina
    env = (servicios.get("conector") or [("", {})])[0][1].get("environment") or {}
    url = expande(env.get("ODOO_URL", "")) if isinstance(env, dict) else ""
    if not url.startswith("https://"):
        err.append(f"[compose] conector: ODOO_URL='{url}' debe ser https:// (el enlace con la oficina va cifrado) (RNF-18)")
    if not (isinstance(env, dict) and str(env.get("ODOO_CA", "")).startswith("/ca/")):
        err.append("[compose] conector: falta ODOO_CA (CA publica de la oficina montada de solo lectura)")
    # D3: el conector esta en la red de enlace solo para SALIR; su servidor debe escuchar unicamente en su IP de la red core (no en 0.0.0.0),
    # para que un contenedor de la red de enlace no alcance el 8000 sin TLS. La IP debe ser fija, de core, y la misma que BIND_HOST.
    bind = str(env.get("BIND_HOST", "")) if isinstance(env, dict) else ""
    rcon = (servicios.get("conector") or [("", {})])[0][1].get("networks") or {}
    ipcore = str(((rcon.get("core") if isinstance(rcon, dict) else None) or {}).get("ipv4_address", ""))
    subred_core = str((((base.get("networks") or {}).get("core") or {}).get("ipam") or {}).get("config", [{}])[0].get("subnet", ""))
    try:
        import ipaddress
        ok_bind = ipaddress.ip_address(bind) in ipaddress.ip_network(subred_core) and not ipaddress.ip_address(bind).is_unspecified
    except ValueError:
        ok_bind = False
    if not ok_bind or bind != ipcore:
        err.append(f"[compose] conector: BIND_HOST='{bind}' debe ser la IP fija del conector en la red core ('{ipcore}' en la subred '{subred_core}'): "
                   "con 0.0.0.0 el 8000 queda visible sin TLS en la red de enlace (D3)")
    # todo Dockerfile del repo (conector, scripts/exporta_yolo, ...) fija su base por digest; las etapas `FROM etapa` se aceptan
    dockerfiles = sorted(p for p in raiz.rglob("Dockerfile*") if p.is_file()
                         and not {"cache", ".git", "node_modules", ".venv", "secrets"} & set(p.relative_to(raiz).parts))
    for df in dockerfiles:
        etapas = set()
        for l in df.read_text().splitlines():
            m = re.match(r"\s*FROM\s+(?:--\S+\s+)?(\S+)(?:\s+AS\s+(\S+))?", l, re.I)
            if not m:
                continue
            if m.group(1) not in etapas and m.group(1).lower() != "scratch" and "@sha256:" not in m.group(1):
                err.append(f"[Dockerfile] {df.relative_to(raiz)}: '{l.strip()}' sin digest sha256 (RNF-27)")
            if m.group(2):
                etapas.add(m.group(2))
    # proxy_cam: TLS interno (nunca una CA publica), solo GET /clip/ y respuesta 404 por defecto
    cf = raiz / "servicios" / "proxy_cam" / "Caddyfile"
    if not cf.exists():
        err.append("[proxy_cam] falta servicios/proxy_cam/Caddyfile")
    else:
        txt = "\n".join(l for l in cf.read_text().splitlines() if not l.lstrip().startswith("#"))
        if "tls internal" not in txt or "local_certs" not in txt:
            err.append("[proxy_cam] el Caddyfile debe usar `tls internal` y `local_certs` (CA interna, sin CA publica)")
        if re.findall(r"reverse_proxy\s+(?!conector-core:8000)\S+", txt):
            err.append("[proxy_cam] reverse_proxy solo puede apuntar a conector-core:8000 (alias del conector en la red core)")
        if 'contains("//")' not in txt or "orig_uri.path" not in txt:
            err.append('[proxy_cam] el matcher @clip debe rechazar la ruta cruda con `//` (not expression {http.request.orig_uri.path}.contains("//")): '
                       "Caddy normaliza las barras al comparar pero reenvia la ruta original (D3)")
        if not re.search(r"/clip/", txt) or not re.search(r"respond\s+\"[^\"]*\"\s+40[34]", txt):
            err.append("[proxy_cam] el Caddyfile debe exponer solo /clip/<id> y responder 404 al resto")
    # enlace.sh: nunca se publica en 0.0.0.0
    es = raiz / "scripts" / "enlace.sh"
    if not es.exists() or "0.0.0.0" not in es.read_text() or "ipv4()" not in es.read_text():
        err.append("[enlace] scripts/enlace.sh debe validar IP_CAMARAS rechazando 0.0.0.0 (nada se publica en todas las interfaces)")
    err += verifica_modelo(raiz, politica, servicios)
    ej = raiz / ".env.ejemplo"
    if not ej.exists() or not re.search(r"^ENLACE=(simulado|lan)\s*$", ej.read_text(), re.M):
        err.append("[enlace] .env.ejemplo debe declarar ENLACE=simulado|lan")
    return err


ADVERTENCIAS = []   # avisos que no son incumplimientos (se imprimen al final)
HEX64 = re.compile(r"[0-9a-f]{64}")
HEX40 = re.compile(r"[0-9a-f]{40}")


def verifica_modelo(raiz: Path, politica: dict, servicios: dict):
    """Modelo YOLOv9: montaje read_only en frigate, MODELO_YOLO valido en .env.ejemplo y entrada en modelos.lock. No lee el .onnx (no existe en CI).
    Los valores PENDIENTE del lock se aceptan, con una advertencia (no es un incumplimiento)."""
    err = []
    pm = politica["modelo"]
    destino = pm["montaje_destino"]
    # montaje del modelo en el servicio frigate: bind de solo lectura hacia /modelos/detector.onnx
    montajes = [v for _, s in (servicios.get("frigate") or []) for v in (s.get("volumes") or [])]
    ok = [v for v in montajes if isinstance(v, dict) and v.get("target") == destino and v.get("type") == "bind" and v.get("read_only") is True]
    if not ok:
        err.append(f"[modelo] frigate debe montar el modelo con type: bind, read_only: true y target {destino} (RNF-27)")
    elif not str(ok[0].get("source", "")).startswith("./cache/modelos/"):
        err.append(f"[modelo] el origen del montaje del modelo debe estar en ./cache/modelos/ (hay '{ok[0].get('source')}')")
    # .env.ejemplo declara MODELO_YOLO valido
    ej = raiz / ".env.ejemplo"
    nombre = None
    if ej.exists():
        m = re.search(r"^MODELO_YOLO=(\S*)\s*$", ej.read_text(), re.M)
        nombre = m.group(1) if m else None
    if not nombre or not re.fullmatch(pm["patron_nombre"], nombre):
        err.append(f"[modelo] .env.ejemplo debe declarar MODELO_YOLO con el patron {pm['patron_nombre']} (hay {nombre!r})")
        return err
    # modelos.lock: una entrada con ese nombre y el formato <nombre> onnx_sha256=.. pt_sha256=.. origen=.. commit_yolov9=..
    lock = raiz / "devsecops" / "entorno" / "modelos.lock"
    if not lock.exists():
        return err + ["[modelo] falta devsecops/entorno/modelos.lock"]
    entradas = [l.split() for l in lock.read_text().splitlines() if l.strip() and not l.lstrip().startswith("#")]
    mias = [e for e in entradas if e[0] == nombre]
    if len(mias) != 1:
        return err + [f"[modelo] modelos.lock debe tener exactamente una entrada para {nombre} (hay {len(mias)})"]
    campos = dict(c.split("=", 1) for c in mias[0][1:] if "=" in c)
    if set(campos) != {"onnx_sha256", "pt_sha256", "origen", "commit_yolov9"} or len(mias[0]) != 5:
        return err + [f"[modelo] la entrada de {nombre} en modelos.lock debe tener exactamente onnx_sha256, pt_sha256, origen y commit_yolov9"]
    pendientes = []
    for k, rx in (("onnx_sha256", HEX64), ("pt_sha256", HEX64), ("commit_yolov9", HEX40)):
        if campos[k] == "PENDIENTE":
            pendientes.append(k)
        elif not rx.fullmatch(campos[k]):
            err.append(f"[modelo] modelos.lock: {nombre}.{k}='{campos[k]}' no tiene el formato esperado")
    if campos["origen"] == "PENDIENTE":
        pendientes.append("origen")
    elif not campos["origen"].startswith("https://"):
        err.append(f"[modelo] modelos.lock: {nombre}.origen debe ser una URL https://")
    if pendientes:
        ADVERTENCIAS.append(f"modelos.lock: {nombre} tiene {', '.join(pendientes)} en PENDIENTE (perfil.sh no arrancara hasta rellenarlos)")
    return err


def verifica(raiz: Path, politica: dict):
    err = []

    err += verifica_compose(raiz, politica)

    # --- plazos y copias
    par = cargar(raiz / "servicios" / "conector" / "config" / "parametros.yaml")
    for k, v in politica["plazos"].items():
        if par.get("plazos", {}).get(k) != v:
            err.append(f"[parametros] plazo {k}={par.get('plazos', {}).get(k)} distinto del exigido {v} (RNF-25)")
    if (par.get("copias_dias") or 10**9) > politica["copias_max_dias"]:
        err.append(f"[parametros] copias_dias={par.get('copias_dias')} supera {politica['copias_max_dias']} (RNF-25)")

    # --- grupos de seguridad
    grupos = set((cargar(raiz / "servicios" / "conector" / "config" / "roles.yaml") or {}).get("grupos", []))
    for g in politica["grupos_requeridos"]:
        if g not in grupos:
            err.append(f"[roles] falta el grupo de seguridad '{g}' exigido por la politica (RNF-43)")

    # --- finalidad por camara
    zonas = cargar(raiz / "servicios" / "conector" / "config" / "zonas.yaml") or {}
    for cam, d in (zonas.get("camaras") or {}).items():
        if not (d or {}).get("finalidad"):
            err.append(f"[zonas] la camara '{cam}' no declara finalidad (RNF-33)")

    # --- secretos: longitud minima y caducidad
    sec = raiz / "secrets"
    hoy = date.today()
    if sec.is_dir():
        for f in sorted(sec.iterdir()):
            if f.suffix == ".meta":
                continue
            valor = f.read_text().strip()
            if len(valor) < politica["password_min"]:
                err.append(f"[secretos] '{f.name}' tiene {len(valor)} caracteres; minimo {politica['password_min']} (RNF-20)")
            meta = Path(str(f) + ".meta")
            if not meta.exists():
                err.append(f"[secretos] '{f.name}' sin archivo .meta de caducidad (A11)")
                continue
            m = dict(l.split("=", 1) for l in meta.read_text().split() if "=" in l)
            creado, caduca = date.fromisoformat(m["creado"]), date.fromisoformat(m["caduca"])
            if caduca < hoy:
                err.append(f"[secretos] '{f.name}' caduco el {caduca} (RNF-21)")
            if f.name == "odoo_bot_api_key" and (caduca - creado).days > politica["clave_api_caducidad_max_dias"]:
                err.append(f"[secretos] la clave de API del bot dura {(caduca - creado).days} dias; maximo "
                           f"{politica['clave_api_caducidad_max_dias']} (A11)")

    # --- T3.9: la escala del reloj (si el conector la declara) debe valer 1 en la configuracion de operacion (R10).
    if "escala_tiempo" in par:
        v = decimal_estricto(par.get("escala_tiempo"))
        if v is None or v != float(politica.get("escala_tiempo", 1)):
            err.append(f"[parametros] escala_tiempo={par.get('escala_tiempo')!r} en conector/config/parametros.yaml distinto de 1 (T3.9, R10)")

    # --- R-1 (Fase 4): accesos.sub_label solo en el perfil core (config/prueba.yaml, ignorado por git), nunca en reglas.yaml
    rg = raiz / "servicios" / "conector" / "config" / "reglas.yaml"
    if rg.exists():
        acc = (cargar(rg) or {}).get("accesos")
        if isinstance(acc, dict) and acc.get("sub_label", False) is not False:
            err.append(f"[conector] reglas.yaml: accesos.sub_label={acc['sub_label']!r}; debe ser false (solo perfil core con prueba.yaml) (RNF-44)")

    # --- R-7: Mosquitto sin acceso anonimo
    mc = raiz / "servicios" / "mosquitto" / "mosquitto.conf"
    if mc.exists():
        anon = [l.split() for l in mc.read_text().splitlines() if l.strip().lower().startswith("allow_anonymous")]
        if not anon or any(len(a) < 2 or a[1].lower() != "false" for a in anon):
            err.append("[mosquitto] allow_anonymous debe estar declarado y valer false (RNF-18)")
        if not any(l.split()[:1] == ["acl_file"] for l in mc.read_text().splitlines() if not l.lstrip().startswith("#")):
            err.append("[mosquitto] falta acl_file: sin ACL cualquier usuario autenticado lee y escribe todos los temas (RNF-18)")

    # --- facial y grabacion en Frigate (config.yml y las configuraciones de demostracion config.demo*.yml, p. ej. la webcam):
    # una demo no puede relajar la privacidad (mismas reglas que la configuracion normal).
    rutas_fc = [raiz / "servicios" / "frigate" / "config.yml"] + sorted((raiz / "servicios" / "frigate").glob("config.demo*.yml"))
    for fc in [r for r in rutas_fc if r.exists()]:
        _n0 = len(err)
        cfg = cargar(fc) or {}
        if cfg.get("model") != politica["modelo"]["model"]:
            err.append(f"[frigate] el bloque model debe ser exactamente {politica['modelo']['model']} (YOLOv9 ONNX); hay {cfg.get('model')!r}")
        fr = cfg.get("face_recognition")
        if not isinstance(fr, dict):
            err.append("[frigate] falta el bloque face_recognition con enabled, recognition_threshold y save_attempts explicitos (RNF-51)")
        else:
            if fr.get("enabled", False) is not politica["facial"]["enabled"]:   # estricto: "false" (texto) no cuenta
                err.append(f"[frigate] face_recognition.enabled debe ser {str(politica['facial']['enabled']).lower()} (RNF-51)")
            # T3.17: con el facial apagado o encendido, el umbral y los intentos guardados deben estar fijados en la configuracion.
            # E-2: el umbral es un NUMERO (no texto, no booleano) finito entre umbral_min y 1; save_attempts, un entero entre 0 y el maximo.
            u = fr.get("recognition_threshold")
            umbral_ok = (isinstance(u, (int, float)) and not isinstance(u, bool) and math.isfinite(u)
                         and politica["facial"]["umbral_min"] <= u <= 1)
            if not umbral_ok:
                err.append(f"[frigate] face_recognition.recognition_threshold={u!r} ausente, no numerico o fuera de "
                           f"{politica['facial']['umbral_min']} a 1 (RNF-51)")
            sa = fr.get("save_attempts")   # ausente = el valor por defecto de Frigate (200): incumple
            if isinstance(sa, bool) or not isinstance(sa, int) or sa < 0 or sa > politica["facial"]["save_attempts_max"]:
                err.append(f"[frigate] face_recognition.save_attempts={sa!r} ausente, negativo o supera "
                           f"{politica['facial']['save_attempts_max']} (RNF-51)")
        # T5.5: en Frigate 0.18 `record.enabled: true` es lo que habilita el clip de los eventos. Se permite SOLO sin grabacion
        # continua ni por movimiento (continuous.days y motion.days explicitos en 0) y con alertas y detecciones <= plazo de la foto.
        pol_dias_rec = politica["plazos"]["foto_sin_confirmar_dias"]
        err += revisa_record(cfg.get("record"), "record", pol_dias_rec, base=None)
        # E-1: Frigate admite face_recognition y record POR CAMARA (sobrescriben el global): un `enabled` distinto de false en una camara
        # evade el control global. (Que Frigate real los admita no esta verificado aqui: la politica es conservadora.)
        camaras = cfg.get("cameras")
        if camaras is not None and not isinstance(camaras, dict):
            err.append("[frigate] cameras debe ser un mapa de camaras")
            camaras = {}
        for cam, c in (camaras or {}).items():
            c = c if isinstance(c, dict) else {}
            fcam = c.get("face_recognition")
            if (isinstance(fcam, dict) and "enabled" in fcam and politica["facial"]["enabled"] is False
                    and fcam["enabled"] is not False):    # con el facial apagado por politica, ninguna camara lo enciende (ni como texto)
                err.append(f"[frigate] cameras.{cam}.face_recognition.enabled={fcam['enabled']!r} debe ser false (RNF-51)")
            rcam = c.get("record")
            if isinstance(rcam, dict):
                err += revisa_record(rcam, f"cameras.{cam}.record", pol_dias_rec, base=cfg.get("record"))
            # T5.5: toda zona con `inertia` igual a la de la politica (3 cuadros, Q22), explicita
            zonas = c.get("zones")
            if zonas is not None and not isinstance(zonas, dict):
                err.append(f"[frigate] cameras.{cam}.zones debe ser un mapa")
                zonas = {}
            for zn, z in (zonas or {}).items():
                iz = z.get("inertia") if isinstance(z, dict) else None
                if isinstance(iz, bool) or iz != politica["frigate"]["inercia_zona"]:
                    err.append(f"[frigate] cameras.{cam}.zones.{zn}.inertia={iz!r}: debe ser {politica['frigate']['inercia_zona']} explicito (Q22)")
            # T5.5: ninguna contrasena literal en el archivo (ni en la URL del flujo): solo {FRIGATE_*}
            for ent in ((c.get("ffmpeg") or {}).get("inputs") or []):
                path = str(ent.get("path", "")) if isinstance(ent, dict) else ""
                m = re.match(r"^[a-z]+://([^/@]*)@", path)
                if m and ":" in m.group(1) and not re.search(r"\{FRIGATE_[A-Za-z0-9_]+\}", m.group(1).split(":", 1)[1]):
                    err.append(f"[frigate] cameras.{cam}.ffmpeg.inputs: credenciales literales en la URL; usar {{FRIGATE_*}} (RNF-20)")

        # T5.5: contrasena de MQTT solo por marcador {FRIGATE_*} (secret/entorno), nunca literal en config.yml
        mq = cfg.get("mqtt")
        if isinstance(mq, dict) and mq.get("enabled", True) is not False:
            pw = mq.get("password")
            if pw is not None and not (isinstance(pw, str) and re.fullmatch(r"\{FRIGATE_[A-Za-z0-9_]+\}", pw)):
                err.append("[frigate] mqtt.password debe ser un marcador {FRIGATE_*} (secret), no un valor literal (RNF-20)")
            if mq.get("user") and pw is None:
                err.append("[frigate] mqtt.user sin mqtt.password: el broker exige autenticacion (RNF-18)")
        # R-7: reconocimiento de matriculas, busqueda semantica, objetos faciales/de placa y conservacion de la foto en Frigate.
        def activo(bloque):      # un bloque `enabled` distinto de false (incluido texto o "on") cuenta como encendido
            return isinstance(bloque, dict) and bloque.get("enabled", False) is not False
        if activo(cfg.get("lpr")):
            err.append("[frigate] lpr.enabled (lectura de matriculas) esta prohibido: no es la finalidad del sistema (RNF-51)")
        if activo(cfg.get("semantic_search")):
            err.append("[frigate] semantic_search.enabled esta prohibido: indexa imagenes con un modelo externo (RNF-51)")
        pol_dias = politica["plazos"]["foto_sin_confirmar_dias"]

        def dias_ok(v):
            return isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v <= pol_dias
        glob = ((cfg.get("snapshots") or {}).get("retain") or {}).get("default") if isinstance(cfg.get("snapshots"), dict) else None
        if glob is not None and not dias_ok(glob):
            err.append(f"[frigate] snapshots.retain.default={glob!r} supera los {pol_dias} dias de la foto sin confirmar (RNF-25)")
        for cam, c in (camaras or {}).items():
            c = c if isinstance(c, dict) else {}
            sn = c.get("snapshots") if isinstance(c.get("snapshots"), dict) else {}
            propio = (sn.get("retain") or {}).get("default") if isinstance(sn.get("retain"), dict) else None
            efectivo = propio if propio is not None else glob
            if (sn.get("enabled", True) is not False) and not dias_ok(efectivo):
                err.append(f"[frigate] cameras.{cam}.snapshots.retain.default={efectivo!r} ausente o mayor que {pol_dias} dias (Frigate conserva 10 por "
                           "defecto) (RNF-25)")
            if activo(c.get("lpr")):
                err.append(f"[frigate] cameras.{cam}.lpr.enabled prohibido (RNF-51)")
            if activo(c.get("semantic_search")):
                err.append(f"[frigate] cameras.{cam}.semantic_search.enabled prohibido (RNF-51)")
            objs = (c.get("objects") or {}).get("track") if isinstance(c.get("objects"), dict) else None
            for o in (objs or []):
                if str(o).lower() in ("face", "license_plate"):
                    err.append(f"[frigate] cameras.{cam}.objects.track incluye '{o}': prohibido (RNF-51)")
        gobj = (cfg.get("objects") or {}).get("track") if isinstance(cfg.get("objects"), dict) else None
        for o in (gobj or []):
            if str(o).lower() in ("face", "license_plate"):
                err.append(f"[frigate] objects.track incluye '{o}': prohibido (RNF-51)")
        # R-1 (Fase 5): bloques de Frigate que sacan datos o amplian la retencion
        for bloque in ("genai", "audio", "notifications"):
            for donde, cfg_x in [("", cfg)] + [(f"cameras.{c_}.", c_v if isinstance(c_v, dict) else {}) for c_, c_v in (camaras or {}).items()]:
                bl = cfg_x.get(bloque)
                if isinstance(bl, dict) and (activo(bl) or bloque == "genai" and ({"provider", "api_key", "base_url"} & set(bl))):
                    err.append(f"[frigate] {donde}{bloque}: prohibido encendido o con proveedor/clave externos (RNF-51/RNF-18)")
        for donde, cfg_x in [("", cfg)] + [(f"cameras.{c_}.", c_v if isinstance(c_v, dict) else {}) for c_, c_v in (camaras or {}).items()]:
            rec_x = cfg_x.get("record") if isinstance(cfg_x.get("record"), dict) else {}
            for nombre in ("alerts", "detections"):
                modo = ((rec_x.get(nombre) or {}).get("retain") or {}).get("mode") if isinstance(rec_x.get(nombre), dict) else None
                if modo is not None and str(modo) == "all":
                    err.append(f"[frigate] {donde}record.{nombre}.retain.mode=all: conserva TODO el video del periodo, no solo el de objetos activos (RNF-25)")
        if isinstance(mq, dict) and str(mq.get("host", "mosquitto")) != "mosquitto":
            err.append(f"[frigate] mqtt.host={mq.get('host')!r}: el broker debe ser el del proyecto (mosquitto) (RNF-18)")
        if fc.name != "config.yml":     # demo: los mensajes nombran el archivo
            err[_n0:] = [e.replace("[frigate]", f"[frigate:{fc.name}]", 1) for e in err[_n0:]]
    return err


def revisa_record(rec, ruta, pol_dias, base):
    """T5.5: `record` sin grabacion continua. Valores efectivos: los del bloque, o los del global (`base`) si la camara no los fija."""
    err = []
    if rec is None:
        return err
    if not isinstance(rec, dict):
        return [f"[frigate] {ruta} debe ser un mapa"]
    base = base if isinstance(base, dict) else {}

    def dias(nombre, *camino):
        for fuente in (rec, base):
            v = fuente
            for k in camino:
                v = v.get(k) if isinstance(v, dict) else None
            if v is not None:
                return v
        return None
    en = rec.get("enabled", False)
    if en is not False and en is not True:
        err.append(f"[frigate] {ruta}.enabled={en!r}: debe ser booleano")
    elif en is True:
        for nombre in ("continuous", "motion"):
            v = dias(nombre, nombre, "days")
            if v is None or isinstance(v, bool) or not isinstance(v, (int, float)) or v != 0:
                err.append(f"[frigate] {ruta}.{nombre}.days={v!r}: con record.enabled: true debe ser 0 explicito (sin grabacion continua ni por movimiento)")
        for nombre in ("alerts", "detections"):
            v = dias(nombre, nombre, "retain", "days")
            if v is None or isinstance(v, bool) or not isinstance(v, (int, float)) or not (0 < v <= pol_dias):
                err.append(f"[frigate] {ruta}.{nombre}.retain.days={v!r}: ausente o fuera de 0 a {pol_dias} dias (RNF-25)")
    return err


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raiz", default=str(Path(__file__).resolve().parents[2]))
    a = ap.parse_args()
    raiz = Path(a.raiz)
    politica = cargar(Path(__file__).resolve().parent / "politica.yaml")
    err = verifica(raiz, politica)
    try:  # excepciones de Trivy (T0.13), si el modulo existe
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import excepciones
        err += excepciones.valida_archivo(raiz / "devsecops" / "politica" / "excepciones.yaml")
    except ImportError:
        pass
    for e in err:
        print("INCUMPLE:", e)
    print(f"check_policy: {len(err)} incumplimiento(s)")
    for w in ADVERTENCIAS:
        print("ADVERTENCIA:", w)
    return 1 if err else 0


if __name__ == "__main__":
    sys.exit(main())
