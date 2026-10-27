# Vivado non-project build:  vivado -mode batch -source hw/boards/xilinx/build.tcl -tclargs arty|basys3
set board [lindex $argv 0]
if {$board eq "basys3"} { set part xc7a35tcpg236-1; set xdc basys3.xdc } else { set part xc7a35ticsg324-1L; set xdc arty_a7.xdc }
set here [file dirname [file normalize [info script]]]
set hw   [file normalize $here/../..]
file mkdir $hw/build/$board
read_verilog -sv [list $hw/uart.v $hw/mvs_core.v $hw/mvs_top.v $here/top_xilinx.v]
read_xdc $here/$xdc
synth_design -top top_xilinx -part $part -verilog_define HW_W=10
opt_design; place_design; route_design
report_timing_summary -file $hw/build/$board/timing.txt
report_utilization    -file $hw/build/$board/util.txt
write_bitstream -force $hw/build/$board/bidirflow_$board.bit
