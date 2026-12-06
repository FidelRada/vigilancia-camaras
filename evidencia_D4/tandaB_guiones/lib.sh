R=${RAIZ:?definir RAIZ=<ruta de mvp_distribuido>}
cd $R; source vm/comun.sh
CAM(){ ssh_vm camaras "$@"; }
OFI(){ ssh_vm oficina "$@"; }
q(){ echo "$1" | OFI 'docker exec -i condo_ofi_postgres psql -U odoo -d condo_dist -tA'; }
est(){ CAM 'docker exec -i condo_cam_conector python - < ~/t4/est.py'; }
