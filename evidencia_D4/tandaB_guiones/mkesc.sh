# genera ESC-34N con hora_local = hora de La Paz del reloj de ESTA VM + 4 s  (los accesos nacen con la hora del reloj de camaras)
cd ~/camaras/servicios/simulador/escenarios
H=$(TZ=America/La_Paz date -d '+4 seconds' +%H:%M:%S); F=$(TZ=America/La_Paz date +%F)
python3 - "$H" <<'PY'
import json,sys
d=json.load(open('ESC-34.json')); d['hora_local']=sys.argv[1]; d['id']='ESC-34N'
json.dump(d,open('ESC-34N.json','w'))
PY
echo "$F $H"
