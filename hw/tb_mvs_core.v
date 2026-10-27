// Testbench: streams hw/sim/vectors.hex into mvs_core, one operation per clock with no stalls,
// and compares every query result with hw/sim/expected.hex from the Python model (hw/model.py).
`timescale 1ns/1ps
`include "params.vh"
module tb_mvs_core;
    reg clk = 0, rst = 1;
    always #5 clk = ~clk;                      // 100 MHz in simulation

    reg  [95:0] vec [0:`NOPS-1];
    reg  [95:0] exp [0:`NQ-1];
    reg         in_valid = 0, in_op = 0, in_sign = 0;
    reg  [63:0] in_key = 0;
    reg  [15:0] in_val = 0;
    wire        q_valid;
    wire [31:0] q_m, q_r;
    wire signed [31:0] q_i;

    mvs_core #(.W(`WBITS), .CW(32), .VW(16)) dut (
        .clk(clk), .rst(rst), .in_valid(in_valid), .in_op(in_op), .in_key(in_key), .in_sign(in_sign),
        .in_val(in_val), .clr(1'b0), .clr_addr({`WBITS{1'b0}}), .q_valid(q_valid), .q_m(q_m), .q_i(q_i), .q_r(q_r));

    integer i, nq = 0, errors = 0, t0, t1;
    initial begin
        $readmemh("vectors.hex", vec);
        $readmemh("expected.hex", exp);
        repeat (3) @(posedge clk);
        rst = 0;
        t0 = $time;
        for (i = 0; i < `NOPS; i = i + 1) begin
            @(negedge clk);
            in_valid = 1;
            in_op   = vec[i][88];
            in_sign = vec[i][80];
            in_val  = vec[i][79:64];
            in_key  = vec[i][63:0];
        end
        @(negedge clk) in_valid = 0;
        t1 = $time;
        repeat (10) @(posedge clk);
        $display("ops=%0d queries=%0d checked=%0d errors=%0d cycles=%0d", `NOPS, `NQ, nq, errors, (t1 - t0) / 10);
        if (errors == 0 && nq == `NQ) $display("PASS: RTL matches the Python model bit for bit");
        else $display("FAIL");
        $finish;
    end

    always @(posedge clk) if (q_valid) begin
        if ({q_m, q_i, q_r} !== exp[nq]) begin
            errors = errors + 1;
            if (errors <= 5) $display("query %0d: got m=%0d i=%0d r=%0d expected m=%0d i=%0d r=%0d", nq, q_m, q_i, q_r,
                                      exp[nq][95:64], $signed(exp[nq][63:32]), exp[nq][31:0]);
        end
        nq = nq + 1;
    end
endmodule
