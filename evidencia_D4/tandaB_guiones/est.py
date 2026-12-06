import urllib.request,json
d=json.load(urllib.request.urlopen('http://10.78.2.10:8000/estado'))
print({k:d[k] for k in ['cola','fallidos','entregados','reintentos','incidencias_emitidas','mensajes']}, 'acc', d['accesos']['emitidos'], 'alertas', list(d['alertas_activas']))
