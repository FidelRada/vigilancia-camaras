# corte.sh SEG NRUNS(x250) OFFSETFECHA
source "$(dirname "$0")/lib.sh"
SEG=$1; NR=$2; PRE="c$(date +%H%M%S)-"
BASEF=$(( $(date +%s) / 60 % 3000 + $3 ))
echo "inicio $(date -Is) prefijo=$PRE segundos=$SEG runs=$NR (x250 eventos)"
echo "previo: incidencias=$(q 'select count(*) from condo_incidencia') accesos=$(q 'select count(*) from condo_registro_acceso')"; est
FALL0=$(est | sed -n "s/.*'fallidos': \([0-9]*\).*/\1/p")
N="select count(*) from condo_incidencia where frigate_id like '%-$PRE%'"
monitor oficina "set_link nic_lan off" >/dev/null; T0=$(date +%s); echo "t=0 NIC LAN de oficina cortada"
ssh_vm oficina 'ip -br link show; ' | head -3
i=0; NEXT=0
while [ $(( $(date +%s) - T0 )) -lt "$SEG" ]; do
  E=$(( $(date +%s) - T0 ))
  if [ $i -lt $NR ] && [ $E -ge $NEXT ]; then
    F=$(date -u -d "2033-01-01 + $(( BASEF + i )) days" +%F)
    echo "t=$E inyecta run $((i+1)) fecha=$F: $(CAM "bash ~/t4/repro.sh $F ${PRE}r$i-")"; i=$((i+1)); NEXT=$((E+65))
  fi
  sleep 20
  T=$(( $(date +%s) - T0 )); echo "t=$T s: $(est) en_odoo=$(q "$N") | host: $(/usr/bin/free -m | awk '/Mem/{print "disp_MiB="$7}')"
  AV=$(/usr/bin/free -m | awk '/Mem/{print $7}'); if [ "$AV" -lt 1500 ]; then echo "ABORTA: memoria disponible $AV MiB < 1500"; break; fi
done
monitor oficina "set_link nic_lan on" >/dev/null; T1=$(date +%s); echo "t=$(( T1 - T0 )) s: enlace restablecido"
for k in $(seq 1 120); do sleep 5; e=$(est); echo "+$(( $(date +%s) - T1 )) s: $e en_odoo=$(q "$N")"; echo "$e" | grep -q "'cola': 0," && break; done
VAC=$(( $(date +%s) - T1 ))
TOT=$(( NR * 250 ))
D=$(q "select count(distinct frigate_id) from condo_incidencia where frigate_id like '%-$PRE%'")
F=$(q "$N")
DUP=$(q "select count(*) from (select frigate_id,regla_id from condo_incidencia where frigate_id like '%-$PRE%' group by 1,2 having count(*)>1) x")
FALL=$(est | sed -n "s/.*'fallidos': \([0-9]*\).*/\1/p")
echo "RESULTADO esperadas=$TOT distintas=$D filas=$F duplicadas=$DUP fallidos=$FALL (previos $FALL0) vaciado_s=$VAC corte_real_s=$(( T1 - T0 ))"
echo "final: incidencias=$(q 'select count(*) from condo_incidencia') accesos=$(q 'select count(*) from condo_registro_acceso')"
