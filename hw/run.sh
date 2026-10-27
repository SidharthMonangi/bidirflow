#!/bin/sh
# Simulate, synthesise and place-and-route the sketch core.
#   needs: ModelSim (vlog/vsim on PATH or MODELSIM=...), pip install yowasp-yosys yowasp-nextpnr-ecp5
set -e
cd "$(dirname "$0")"
M=${MODELSIM:-/c/intelFPGA/18.1/modelsim_ase/win32aloem}
python model.py vectors --w 10 --n 20000
mkdir -p build
(cd sim && "$M/vlib" work >/dev/null 2>&1 || true
 "$M/vlog" -quiet +incdir+. ../uart.v ../mvs_core.v ../mvs_top.v ../tb_mvs_core.v ../tb_mvs_top.v
 "$M/vsim" -c -quiet tb_mvs_core -do "run -all; quit -f" | grep -E "ops=|PASS|FAIL"
 "$M/vsim" -c -quiet tb_mvs_top -do "run -all; quit -f" | grep -E "ops=|PASS|FAIL")   # whole board design over the UART, a few minutes
yowasp-yosys -q synth.ys
yowasp-nextpnr-ecp5 --85k --package CABGA756 --json build/mvs_core.json --textcfg build/mvs_core.config \
    --freq 75 --seed 1 --log build/pnr.log -q
grep -E "Max frequency|DP16KD:|MULT18X18D:|TRELLIS_COMB:" build/pnr.log | tail -4
