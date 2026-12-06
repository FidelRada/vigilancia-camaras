# desfase.sh DELTA_S ETIQ [OFFSET_FECHA]
source "$(dirname "$0")/lib.sh"
D=$1; L=$2; PRE="d${L}$(date +%H%M)-"
echo "=== desfase $D s ($L) $(date -Is) ==="
echo "oficina: $(OFI 'date -u +%T.%N')  camaras: $(CAM 'date -u +%T.%N')"
CAM "sudo timedatectl set-ntp false; sudo date -u -s @\$(( \$(date +%s) + ($D) ))" >/dev/null
echo "tras ajuste: oficina $(OFI 'date -u +%T')  camaras $(CAM 'date -u +%T')"; CAM 'timedatectl | grep -E "synchronized|NTP service"'
echo "--- revisa_reloj.sh (aviso de arranque, comparacion con cabecera Date de Odoo)"
CAM 'cd ~/camaras; . scripts/enlace.sh >/dev/null 2>&1; bash scripts/revisa_reloj.sh 2>&1'
echo "--- reinicio del conector y lineas de su log de arranque (reloj/aviso/error/ssl)"
CAM 'docker restart condo_cam_conector >/dev/null; sleep 8; docker logs --since 20s condo_cam_conector 2>&1 | grep -i -E "reloj|aviso|error|date|warn|ssl|cert" | head -10; echo "(fin log)"'
sleep 5; est
FI=$(date -u -d "2033-01-01 + $(( $(date +%s) / 60 % 3000 + ${3:-0} )) days" +%F)
AC0=$(q 'select count(*) from condo_registro_acceso'); IN0=$(q 'select count(*) from condo_incidencia')
echo "previo: incidencias=$IN0 accesos=$AC0 camaras=$(CAM 'date -u +%T') oficina=$(OFI 'date -u +%T')"
FH=$(CAM 'bash ~/t4/mkesc.sh'); FE=${FH% *}; echo "FASE ACCESOS: ESC-34N con hora del reloj de camaras ($FH La Paz)"
CAM "bash ~/t4/repro.sh $FE ${PRE}a- ESC-34N"; sleep 55; est
AC1=$(q 'select count(*) from condo_registro_acceso'); NA=$((AC1-AC0))
echo "accesos nuevos=$NA claves distintas=$(q "select count(distinct clave_idempotencia) from (select clave_idempotencia from condo_registro_acceso order by id desc limit $NA) x")"
q "select id, sentido, fecha_hora, to_char(create_date,'HH24:MI:SS') cr, round(extract(epoch from (create_date - fecha_hora))) dif_s from condo_registro_acceso order by id desc limit $NA"
echo "log Odoo (ajustes de fecha): $(OFI 'docker logs --since 3m condo_ofi_odoo 2>&1 | grep -i -E "se ajusta|reloj" | tail -3')"
echo "FASE INCIDENCIAS: ESC-24 (fecha $FI, 250 objetos)"
CAM "bash ~/t4/repro.sh $FI ${PRE}i- ESC-24"
N="frigate_id like '%-${PRE}i-%'"
for k in $(seq 1 24); do sleep 10; e=$(est); echo "+$((k*10)) s $e en_odoo=$(q "select count(*) from condo_incidencia where $N")"; echo "$e" | grep -q "'cola': 0," && [ $k -ge 8 ] && break; done
echo "incidencias: distintas=$(q "select count(distinct frigate_id) from condo_incidencia where $N") filas=$(q "select count(*) from condo_incidencia where $N") dup=$(q "select count(*) from (select frigate_id,regla_id from condo_incidencia where $N group by 1,2 having count(*)>1) x")"
echo "incidencias nuevas (hora de Odoo): create_date min/max, detectado_en min, vencimiento min:"
q "select min(create_date), max(create_date), min(detectado_en), min(fecha_vencimiento) from condo_incidencia where $N"
echo "alertas conector: $(est | grep -o 'alertas.*')"
echo "log Odoo (6 min, filtro ajust/fecha/reloj/warn): $(OFI 'docker logs --since 6m condo_ofi_odoo 2>&1 | grep -i -E "ajust|reloj|WARNING" | tail -5')"
