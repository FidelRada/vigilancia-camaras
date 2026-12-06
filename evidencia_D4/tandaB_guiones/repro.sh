# repro.sh FECHA PREFIJO
docker exec condo_cam_simtmp python -c "
import urllib.request,json
r=urllib.request.Request('http://127.0.0.1:5001/control/reproducir',json.dumps({'escenario':'${3:-ESC-24}','fecha':'$1','prefijo':'$2'}).encode(),{'Content-Type':'application/json'})
print(urllib.request.urlopen(r).read().decode())"
