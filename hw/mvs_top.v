// Board-independent top level: the sketch core behind a UART, for testing on a real FPGA.
//
// The host loads a batch of operations into an on-chip buffer over the UART, then starts a burst:
// the batch is fed to the core at one operation per clock at the full core clock, the query results
// are collected in a second buffer, and the host reads them back with the measured cycle count.
// The counters keep their values between batches, so a long test is sent as many batches.
//
// Commands (host -> board), multi-byte fields big-endian:
//   'I'                      -> 'B' 'F' 'S' '1' W AW                 identify (row width 2^W, buffer 2^AW)
//   'C'                      -> 'K'                                  zero all counters
//   'L' n[15:0] n*12 bytes   -> 'K'                                  load n <= 2^AW operations, each
//                                                                    op[7:0] sign[7:0] val[15:0] key[63:0]
//                                                                    (op 0 = update, 1 = query; sign 1 = -1)
//   'G'                      -> 'D' span[31:0] nres[15:0] nres*12    run the loaded batch; span = clocks from
//                                                                    the first to the last operation issued
//                                                                    (= n when no clock was lost), then one
//                                                                    m[31:0] i[31:0] r[31:0] per query
module mvs_top #(
    parameter W      = 10,
    parameter AW     = 11,
    parameter CLK_HZ = 75_000_000,
    parameter BAUD   = 1_000_000
) (
    input  wire       clk,
    input  wire       rst,           // active high, synchronous
    input  wire       rx,
    output wire       tx,
    output wire [7:0] led
);
    localparam DIV = CLK_HZ / BAUD;
    localparam [7:0] OPB = 8'd12;

    // ---------------- UART
    wire [7:0] rx_data;
    wire       rx_valid;
    reg  [7:0] tx_data = 0;
    reg        tx_start = 0;
    wire       tx_busy;
    uart_rx #(.DIV(DIV)) urx (.clk(clk), .rx(rx), .data(rx_data), .valid(rx_valid));
    uart_tx #(.DIV(DIV)) utx (.clk(clk), .start(tx_start), .data(tx_data), .tx(tx), .busy(tx_busy));
    wire tx_ready = ~tx_busy & ~tx_start;

    // ---------------- buffers (block RAM)
    reg  [81:0] inbuf  [0:(1<<AW)-1];   // {op, sign, val[15:0], key[63:0]}
    reg  [95:0] outbuf [0:(1<<AW)-1];   // {m, i, r}
    reg  [AW-1:0] in_raddr = 0, out_raddr = 0;
    reg  [81:0] in_q, in_r;
    reg  [95:0] out_q, out_r;
    always @(posedge clk) begin
        in_q  <= inbuf[in_raddr];
        in_r  <= in_q;                   // second register: the RAM output does not drive the hash multipliers directly
        out_q <= outbuf[out_raddr];
        out_r <= out_q;
    end

    // ---------------- sketch core
    reg         c_valid0 = 0, c_valid = 0, c_clr = 0;
    reg  [W-1:0] c_clr_addr = 0;
    wire        q_valid;
    wire [31:0] q_m, q_r;
    wire signed [31:0] q_i;
    mvs_core #(.W(W), .CW(32), .VW(16)) core (
        .clk(clk), .rst(rst), .in_valid(c_valid), .in_op(in_r[81]), .in_key(in_r[63:0]), .in_sign(in_r[80]),
        .in_val(in_r[79:64]), .clr(c_clr), .clr_addr(c_clr_addr),
        .q_valid(q_valid), .q_m(q_m), .q_i(q_i), .q_r(q_r));

    // ---------------- control
    localparam S_IDLE = 4'd0, S_ID = 4'd1, S_CLR = 4'd2, S_LEN = 4'd3, S_LOAD = 4'd4, S_ACK = 4'd5,
               S_GO = 4'd6, S_DRAIN = 4'd7, S_HDR = 4'd8, S_RES = 4'd9;
    reg [3:0]   st = S_IDLE;
    reg [16:0]  n = 0;                  // operations in the buffer
    reg [16:0]  cnt = 0;                // general counter (bytes, operations, results)
    reg [3:0]   bi = 0;                 // byte index within a 12-byte record
    reg [95:0]  sh = 0;                 // incoming record
    reg [AW:0]  nres = 0;
    reg [31:0]  clk_n = 0, t_first = 0, t_last = 0;
    reg         issue = 0, got_first = 0;
    reg [4:0]   drain = 0;
    wire [31:0] span = t_last - t_first + 1;

    // bytes of the identify reply and of the result header
    function [7:0] id_byte(input [2:0] k);
        case (k)
            0: id_byte = "B"; 1: id_byte = "F"; 2: id_byte = "S"; 3: id_byte = "1";
            4: id_byte = W;   default: id_byte = AW;
        endcase
    endfunction
    wire [55:0] hdr = {8'h44, span, {(15 - AW){1'b0}}, nres};   // 'D' span nres

    always @(posedge clk) begin
        clk_n    <= clk_n + 1'b1;
        tx_start <= 1'b0;
        c_clr    <= 1'b0;
        // results of a burst go to the output buffer in order
        if (q_valid) begin
            outbuf[nres[AW-1:0]] <= {q_m, q_i, q_r};
            nres <= nres + 1'b1;
        end
        // issue one buffered operation per clock: address at clock t, data and valid at t + 2
        c_valid0 <= issue;
        c_valid  <= c_valid0;
        if (c_valid) begin
            if (!got_first) begin t_first <= clk_n; got_first <= 1'b1; end
            t_last <= clk_n;
        end
        if (rst) begin
            st <= S_IDLE; issue <= 1'b0; c_valid0 <= 1'b0; c_valid <= 1'b0;
        end else case (st)
            S_IDLE: if (rx_valid) begin
                cnt <= 0;
                case (rx_data)
                    "I": st <= S_ID;
                    "C": st <= S_CLR;
                    "L": st <= S_LEN;
                    "G": begin
                             nres <= 0; got_first <= 1'b0; out_raddr <= 0;
                             if (n != 0) begin st <= S_GO; in_raddr <= 0; issue <= 1'b1; end
                             else st <= S_HDR;
                         end
                    default: st <= S_IDLE;
                endcase
            end
            S_ID: if (tx_ready) begin
                if (cnt == 6) st <= S_IDLE;
                else begin tx_data <= id_byte(cnt[2:0]); tx_start <= 1'b1; cnt <= cnt + 1'b1; end
            end
            S_CLR: begin
                c_clr <= 1'b1;
                c_clr_addr <= cnt[W-1:0];
                cnt <= cnt + 1'b1;
                if (cnt == (1 << W) - 1) st <= S_ACK;
            end
            S_LEN: if (rx_valid) begin
                if (cnt == 0) begin n[15:8] <= rx_data; cnt <= 1; end
                else begin
                    n[7:0] <= rx_data; cnt <= 0; bi <= 0;
                    st <= ({n[15:8], rx_data} == 16'd0) ? S_ACK : S_LOAD;
                end
            end
            S_LOAD: if (rx_valid) begin
                sh <= {sh[87:0], rx_data};
                if (bi == OPB - 1) begin
                    bi <= 0;
                    inbuf[cnt[AW-1:0]] <= {sh[80], sh[72], sh[71:56], sh[55:0], rx_data};   // op = byte 0 bit 0, sign = byte 1 bit 0
                    cnt <= cnt + 1'b1;
                    if (cnt + 1'b1 == n) st <= S_ACK;
                end else bi <= bi + 1'b1;
            end
            S_ACK: if (tx_ready) begin tx_data <= "K"; tx_start <= 1'b1; st <= S_IDLE; end
            S_GO: begin
                if (in_raddr == n - 1'b1) begin issue <= 1'b0; drain <= 0; st <= S_DRAIN; end
                else in_raddr <= in_raddr + 1'b1;
            end
            S_DRAIN: begin                                  // let the core pipeline empty
                drain <= drain + 1'b1;
                if (drain == 5'd31) begin st <= S_HDR; cnt <= 0; out_raddr <= 0; end
            end
            S_HDR: if (tx_ready) begin
                if (cnt == 7) begin st <= (nres == 0) ? S_IDLE : S_RES; cnt <= 0; bi <= 0; end
                else begin tx_data <= hdr[55 - 8 * cnt[2:0] -: 8]; tx_start <= 1'b1; cnt <= cnt + 1'b1; end
            end
            S_RES: if (tx_ready) begin                      // out_r follows out_raddr long before the next byte
                tx_data <= out_r[95 - 8 * bi -: 8];
                tx_start <= 1'b1;
                if (bi == OPB - 1) begin
                    bi <= 0;
                    if (out_raddr == nres - 1'b1) st <= S_IDLE;
                    else out_raddr <= out_raddr + 1'b1;
                end else bi <= bi + 1'b1;
            end
            default: st <= S_IDLE;
        endcase
    end

    // LEDs: heartbeat, busy, receive activity, last burst lost no clock
    reg [25:0] hb = 0;
    reg        rx_t = 0, ok = 0;
    always @(posedge clk) begin
        hb <= hb + 1'b1;
        if (rx_valid) rx_t <= ~rx_t;
        if (st == S_HDR && cnt == 0) ok <= (span == n);
    end
    assign led = {4'b0000, ok, rx_t, st != S_IDLE, hb[25]};
endmodule
