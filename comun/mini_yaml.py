"""Lector de un subconjunto de YAML con la libreria estandar (sin PyYAML: no hay descargas en el MVP).

Admite: comentarios (#), mapas anidados por sangria, listas con '- ' (de escalares o de mapas), escalares
(enteros, decimales, true/false/null, cadenas con o sin comillas) y listas en linea [a, b]. Nada mas
(sin anclas, sin bloques multilinea, sin mapas en linea). Se contrasta con PyYAML en pruebas/unitarias.
"""
import re


def _quita_comentario(t):
    comilla = None
    for i, c in enumerate(t):
        if comilla:
            if c == comilla:
                comilla = None
        elif c in "\"'":
            comilla = c
        elif c == "#" and (i == 0 or t[i - 1] in " \t"):
            return t[:i]
    return t


def _escalar(s):
    s = s.strip()
    if s == "":
        return None
    if s[0] in "\"'" and s[-1] == s[0] and len(s) >= 2:
        return s[1:-1]
    if s.startswith("[") and s.endswith("]"):
        cuerpo = s[1:-1].strip()
        return [_escalar(p) for p in _separa(cuerpo)] if cuerpo else []
    bajo = s.lower()
    if bajo in ("true", "false"):
        return bajo == "true"
    if bajo in ("null", "~"):
        return None
    if re.fullmatch(r"[-+]?\d+", s):
        return int(s)
    if re.fullmatch(r"[-+]?\d*\.\d+([eE][-+]?\d+)?", s):
        return float(s)
    return s


def _separa(s):
    partes, actual, comilla = [], "", None
    for c in s:
        if comilla:
            actual += c
            if c == comilla:
                comilla = None
        elif c in "\"'":
            comilla = c
            actual += c
        elif c == ",":
            partes.append(actual)
            actual = ""
        else:
            actual += c
    partes.append(actual)
    return partes


def _clave_valor(t):
    m = re.match(r"""^("[^"]*"|'[^']*'|[^\s:][^:]*?)\s*:(?:\s+(.*))?$""", t)
    if not m:
        return None
    k = m.group(1)
    if k[0] in "\"'":
        k = k[1:-1]
    return k, m.group(2)


def carga(texto):
    lineas = []
    for crudo in texto.splitlines():
        t = _quita_comentario(crudo).rstrip()
        if t.strip():
            lineas.append((len(t) - len(t.lstrip(" ")), t.strip()))
    if not lineas:
        return None
    valor, pos = _bloque(lineas, 0, lineas[0][0])
    if pos != len(lineas):
        raise ValueError("YAML no admitido cerca de: %r" % (lineas[pos][1],))
    return valor


def _bloque(ls, i, sangria):
    if ls[i][1].startswith("- ") or ls[i][1] == "-":
        return _lista(ls, i, sangria)
    return _mapa(ls, i, sangria)


def _mapa(ls, i, sangria, inicial=None):
    d = {} if inicial is None else inicial
    while i < len(ls) and ls[i][0] == sangria and not ls[i][1].startswith("- "):
        kv = _clave_valor(ls[i][1])
        if kv is None:
            raise ValueError("linea no admitida: %r" % ls[i][1])
        k, v = kv
        i += 1
        if v is None or v == "":
            if i < len(ls) and (ls[i][0] > sangria or (ls[i][0] == sangria and ls[i][1].startswith("- "))):
                d[k], i = _bloque(ls, i, ls[i][0])
            else:
                d[k] = None
        else:
            d[k] = _escalar(v)
    return d, i


def _lista(ls, i, sangria):
    out = []
    while i < len(ls) and ls[i][0] == sangria and (ls[i][1].startswith("- ") or ls[i][1] == "-"):
        resto = ls[i][1][2:].strip() if ls[i][1] != "-" else ""
        kv = _clave_valor(resto) if resto else None
        if kv is not None:
            # elemento mapa: la primera clave va en la linea del guion; las demas, con sangria sangria+2
            ls = list(ls)
            ls[i] = (sangria + 2, resto)
            elem, i = _mapa(ls, i, sangria + 2)
            out.append(elem)
        else:
            out.append(_escalar(resto))
            i += 1
    return out, i
