// Testbench for the whole board design: a host written in Verilog drives the UART line bit by bit with
// the same protocol as hw/host.py (identify, clear, then load / go in batches), decodes the replies,
// and compares every query result with hw/sim/expected.hex.
`timescale 1ns/1ps
`include "params.vh"
module tb_mvs_top;
    localparam DIV = 8, AW = 11;              // 8 clocks per UART bit keeps the simulation short
    reg clk = 0;
    always #5 clk = ~clk;
    reg rst = 1, rx = 1;
    wire tx;
    wire [7:0] led;
    mvs_top #(.W(`WBITS), .AW(AW), .CLK_HZ(DIV), .BAUD(1)) dut (.clk(clk), .rst(rst), .rx(rx), .tx(tx), .led(led));

    reg [95:0] vec [0:`NOPS-1];
    reg [95:0] exp [0:`NQ-1];

    // host -> board
    task send(input [7:0] b);
        integer k;
        begin
            rx = 0; repeat (DIV) @(posedge clk);
            for (k = 0; k < 8; k = k + 1) begin rx = b[k]; repeat (DIV) @(posedge clk); end
            rx = 1; repeat (DIV) @(posedge clk);
        end
    endtask

    // board -> host: decoder fills a queue
    reg [7:0] q [0:65535];
    integer qw = 0, qr = 0;
    initial begin : dec
        integer k;
        reg [7:0] b;
        forever begin
            @(negedge tx);
            repeat (DIV / 2) @(posedge clk);
            for (k = 0; k < 8; k = k + 1) begin repeat (DIV) @(posedge clk); b[k] = tx; end
            repeat (DIV) @(posedge clk);
            q[qw % 65536] = b; qw = qw + 1;
        end
    end
    task recv(output [7:0] b);
        begin
            while (qr == qw) @(posedge clk);
            b = q[qr % 65536]; qr = qr + 1;
        end
    endtask

    integer s, i, n, nb, nq = 0, errors = 0, lost = 0, k;
    reg [7:0] b;
    reg [31:0] span;
    reg [15:0] nres;
    reg [95:0] r;
    reg [47:0] id;
    initial begin
        $readmemh("vectors.hex", vec);
        $readmemh("expected.hex", exp);
        repeat (4) @(posedge clk); rst = 0;
        send("I");
        for (k = 0; k < 6; k = k + 1) begin recv(b); id = {id[39:0], b}; end
        $display("identify: %s W=%0d AW=%0d", id[47:16], id[15:8], id[7:0]);
        send("C"); recv(b); if (b != "K") $display("clear: no ack");
        nb = 0;
        for (s = 0; s < `NOPS; s = s + (1 << AW)) begin
            n = (`NOPS - s < (1 << AW)) ? `NOPS - s : (1 << AW);
            send("L"); send(n[15:8]); send(n[7:0]);
            for (i = 0; i < n; i = i + 1)
                for (k = 0; k < 12; k = k + 1) send(vec[s + i][95 - 8 * k -: 8]);
            recv(b); if (b != "K") $display("load: no ack");
            send("G");
            recv(b); if (b != "D") $display("go: bad header %h", b);
            for (k = 0; k < 4; k = k + 1) begin recv(b); span = {span[23:0], b}; end
            for (k = 0; k < 2; k = k + 1) begin recv(b); nres = {nres[7:0], b}; end
            if (span != n) lost = lost + 1;
            for (i = 0; i < nres; i = i + 1) begin
                for (k = 0; k < 12; k = k + 1) begin recv(b); r = {r[87:0], b}; end
                if (r !== exp[nq]) begin
                    errors = errors + 1;
                    if (errors <= 5) $display("query %0d: got %h expected %h", nq, r, exp[nq]);
                end
                nq = nq + 1;
            end
            nb = nb + 1;
            $display("burst %0d: %0d operations in %0d clocks, %0d results", nb, n, span, nres);
        end
        $display("ops=%0d bursts=%0d queries=%0d/%0d errors=%0d lost=%0d", `NOPS, nb, nq, `NQ, errors, lost);
        if (errors == 0 && nq == `NQ && lost == 0) $display("PASS: board design matches the Python model over the UART");
        else $display("FAIL");
        $finish;
    end
endmodule
