#!/bin/sh
# ULX3S bitstream with the open-source flow:  sh hw/boards/ulx3s/build.sh [85k|45k]
#   (the 12F and 25F have 28 multipliers; the hash stage needs 30)
#   needs: pip install yowasp-yosys yowasp-nextpnr-ecp5   (ecppack comes with nextpnr-ecp5)
#   program: openFPGALoader -b ulx3s hw/build/ulx3s/bidirflow_ulx3s_85k.bit   (or fujprog)
set -e
cd "$(dirname "$0")/../.."
DEV=${1:-85k}
AW=11
mkdir -p build/ulx3s
yowasp-yosys -q -l build/ulx3s/synth_$DEV.log -p "read_verilog -DHW_W=10 uart.v mvs_core.v mvs_top.v boards/ulx3s/top_ulx3s.v; \
    chparam -set AW $AW mvs_top; synth_ecp5 -top top_ulx3s -json build/ulx3s/top_$DEV.json"
yowasp-nextpnr-ecp5 --$DEV --package CABGA381 --json build/ulx3s/top_$DEV.json --lpf boards/ulx3s/ulx3s.lpf \
    --textcfg build/ulx3s/top_$DEV.config --log build/ulx3s/pnr_$DEV.log -q
yowasp-ecppack --compress build/ulx3s/top_$DEV.config build/ulx3s/bidirflow_ulx3s_$DEV.bit
grep -E "Max frequency for clock|DP16KD:|MULT18X18D:|TRELLIS_COMB:|EHXPLLL:" build/ulx3s/pnr_$DEV.log | tail -6
ls -l build/ulx3s/bidirflow_ulx3s_$DEV.bit
