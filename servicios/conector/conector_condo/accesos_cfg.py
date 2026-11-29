"""T4.1: validacion del bloque `accesos` de reglas.yaml (zonas exterior/interior por camara, RF-06).

Cada camara de acceso declara sus zonas con `tipo` (exterior | interior), las zonas con que `limita_con` (contiguidad fisica) y su
`par` (la zona del otro lado del cruce). Un par solo es valido si es reciproco, de tipos opuestos, de la misma camara y las dos zonas
son contiguas entre si: dos zonas NO contiguas declaradas como par se rechazan al cargar (el conector no arranca). Sin bloque
`accesos` el registro de accesos queda desactivado.
"""
TIPOS = ("exterior", "interior")


class ConfigAccesos(ValueError):
    pass


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def valida(cfg):
    """Devuelve la configuracion normalizada o None si no hay bloque `accesos`. Lanza ConfigAccesos con el motivo."""
    a = cfg.get("accesos")
    if a is None:
        return None
    if not isinstance(a, dict):
        raise ConfigAccesos("accesos debe ser un mapa")
    ventana = a.get("ventana_s", 10)
    if not _num(ventana) or not 0 < ventana <= 60:
        raise ConfigAccesos("accesos.ventana_s debe ser un numero mayor que 0 y de hasta 60 s")
    etiquetas = a.get("etiquetas")
    validas = set(cfg.get("etiquetas_validas") or [])
    if not isinstance(etiquetas, list) or not etiquetas or not all(isinstance(e, str) for e in etiquetas) \
            or (validas and not set(etiquetas) <= validas):
        raise ConfigAccesos("accesos.etiquetas debe ser una lista no vacia de etiquetas validas (%s)" % ", ".join(sorted(validas)))
    sub_label = a.get("sub_label", False)
    if not isinstance(sub_label, bool):
        raise ConfigAccesos("accesos.sub_label debe ser true o false (solo perfil core; vacio en operacion normal)")
    if sub_label and not cfg.get("_prueba"):       # R-1 (Fase 4): solo el perfil core (config/prueba.yaml, ignorado por git) puede encenderlo
        raise ConfigAccesos("accesos.sub_label: true solo se acepta con config/prueba.yaml (perfil core); en reglas.yaml no")
    reciente = a.get("visto_reciente_s", 2)
    if not _num(reciente) or not 0 <= reciente <= 30:
        raise ConfigAccesos("accesos.visto_reciente_s debe ser un numero entre 0 y 30")
    max_tramos = a.get("max_tramos", 2000)       # R-2 (Fase 4): tope del estado de sentido; ver LIMITES.md
    if isinstance(max_tramos, bool) or not isinstance(max_tramos, int) or not 50 <= max_tramos <= 20000:
        raise ConfigAccesos("accesos.max_tramos debe ser un entero entre 50 y 20000")
    lista = a.get("zonas")
    if not isinstance(lista, list) or not lista:
        raise ConfigAccesos("accesos.zonas debe ser una lista no vacia")
    zonas = {}
    for z in lista:
        if not isinstance(z, dict):
            raise ConfigAccesos("cada zona de acceso debe ser un mapa")
        cam, nombre, tipo = z.get("camara"), z.get("nombre"), z.get("tipo")
        if not all(isinstance(x, str) and x.strip() for x in (cam, nombre)):
            raise ConfigAccesos("cada zona de acceso necesita camara y nombre")
        if tipo not in TIPOS:
            raise ConfigAccesos("zona %s/%s: tipo debe ser exterior o interior (es %r)" % (cam, nombre, tipo))
        if (cam, nombre) in zonas:
            raise ConfigAccesos("zona %s/%s repetida" % (cam, nombre))
        limita = z.get("limita_con", [])
        if limita is None:
            limita = []
        if not isinstance(limita, list) or not all(isinstance(x, str) for x in limita):
            raise ConfigAccesos("zona %s/%s: limita_con debe ser una lista de nombres" % (cam, nombre))
        zonas[(cam, nombre)] = {"tipo": tipo, "par": z.get("par"), "limita_con": list(limita)}
    de_norma = {r.get("zona") for r in cfg.get("reglas", [])}
    for (cam, nombre), z in zonas.items():
        if nombre in de_norma:
            raise ConfigAccesos("zona %s/%s: una zona de acceso no puede ser tambien zona de norma" % (cam, nombre))
        par = z["par"]
        if not isinstance(par, str) or (cam, par) not in zonas or par == nombre:
            raise ConfigAccesos("zona %s/%s: su par %r no esta declarada en la misma camara" % (cam, nombre, par))
        otro = zonas[(cam, par)]
        if otro["tipo"] == z["tipo"]:
            raise ConfigAccesos("zona %s/%s y %s: un par necesita tipos opuestos (exterior e interior)" % (cam, nombre, par))
        if otro["par"] != nombre:
            raise ConfigAccesos("zona %s/%s: el par no es reciproco (%s apunta a %r)" % (cam, nombre, par, otro["par"]))
        if par not in z["limita_con"] or nombre not in otro["limita_con"]:
            raise ConfigAccesos("zona %s/%s y %s no son contiguas (cada una debe figurar en limita_con de la otra)" % (cam, nombre, par))
    return {"ventana_s": float(ventana), "etiquetas": set(etiquetas), "sub_label": sub_label, "reciente_s": float(reciente),
            "max_tramos": max_tramos, "zonas": zonas}
