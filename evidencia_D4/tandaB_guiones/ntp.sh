source "$(dirname "$0")/lib.sh"
CAM 'sudo timedatectl set-ntp true'; T=$(date +%s)
for i in $(seq 1 30); do sleep 2; c=$(CAM 'date +%s.%N'); o=$(OFI 'date +%s.%N'); s=$(CAM 'timedatectl show -p NTPSynchronized --value'); echo "+$(( $(date +%s)-T )) s dif_camaras-oficina=$(python3 -c "print(round($c-$o,2))") sync=$s"; [ "$s" = yes ] && python3 -c "import sys;sys.exit(0 if abs($c-$o)<1 else 1)" && break; done
