// BidirFlow Matched-Volume Sketch core: one Count-Min array C and one Count-Sketch array S,
// D = 5 rows of 2^W counters each, held in on-chip block RAM.
//
// One operation per clock, fully pipelined:
//   op = 0  update   C[r][h_r(key)] += val ;  S[r][h'_r(key)] += g_r(key) * sign * val
//   op = 1  query    m = min_r C[r][h_r(key)]
//                    i = median_r g_r(key) * S[r][h'_r(key)]
//                    r = max(0, m - |i|)          (matched two-way volume, R = M - |I|)
// Query results appear on q_valid a fixed number of clocks after the query is presented.
//
// Pipeline: S0-S1 hash -> S2 block-RAM read -> S3 RAM output register -> S3b add and write back (updates) / capture (queries)
//           -> S3c register -> S4 compare -> S5 rank -> S6 median and min -> out (|I| and R). A read that misses the write of the previous
// operation to the same counter is corrected by forwarding, so back-to-back updates to one key
// are exact. Row hashes are multiply-add-shift on the folded 64-bit key (keys are already
// SplitMix64 outputs): h = (A * (key_hi ^ key_lo) + B) mod 2^32, index = top W bits,
// sign = the next bit.
module mvs_core #(
    parameter W  = 12,            // log2 of the row width
    parameter CW = 32,            // counter width (bits)
    parameter VW = 16             // update value width (bits, unsigned)
) (
    input  wire                 clk,
    input  wire                 rst,
    input  wire                 in_valid,
    input  wire                 in_op,        // 0 = update, 1 = query
    input  wire [63:0]          in_key,
    input  wire                 in_sign,      // 0 = +1 (forward / inflow), 1 = -1
    input  wire [VW-1:0]        in_val,
    input  wire                 clr,          // zero the counters at clr_addr in every row (no operations in flight)
    input  wire [W-1:0]         clr_addr,
    output reg                  q_valid,
    output reg  [CW-1:0]        q_m,          // total volume estimate (unsigned)
    output reg  signed [CW-1:0] q_i,          // net flow estimate (signed)
    output reg  [CW-1:0]        q_r           // matched volume estimate
);
    localparam D = 5;

    // multiply-add-shift constants: Count-Min rows 0..4, then Count-Sketch rows 0..4 (A odd)
    function [63:0] hconst;
        input integer j;
        case (j)
            0: hconst = {32'h9E3779B1, 32'h7F4A7C15};
            1: hconst = {32'h85EBCA77, 32'hC2B2AE3D};
            2: hconst = {32'h27D4EB2F, 32'h165667B1};
            3: hconst = {32'hD3A2646D, 32'hFD7046C5};
            4: hconst = {32'hB55A4F09, 32'h94D049BB};
            5: hconst = {32'hBF58476D, 32'h1CE4E5B9};
            6: hconst = {32'h2545F491, 32'h4F6CDD1D};
            7: hconst = {32'hD6E8FEB9, 32'h6659FD93};
            8: hconst = {32'hA0761D65, 32'hE7037ED1};
            9: hconst = {32'h8EBC6AF1, 32'h589965CD};
            default: hconst = 64'h0;
        endcase
    endfunction

    // ---------------- S0/S1: hash in two stages (16-bit partial products, then sum)
    //   (A * x) mod 2^32 = Alo*xlo + ((Alo*xhi + Ahi*xlo) << 16)   (mod 2^32)
    wire [31:0] fold = in_key[63:32] ^ in_key[31:0];
    reg         s0_v, s0_op, s0_sg;
    reg [VW-1:0] s0_val;
    reg [31:0]  p0 [0:2*D-1];
    reg [15:0]  p1 [0:2*D-1];
    reg         s1_v, s1_op, s1_sg;
    reg [VW-1:0] s1_val;
    reg [W-1:0] s1_ic [0:D-1];
    reg [W-1:0] s1_is [0:D-1];
    reg         s1_g  [0:D-1];
    integer k0, k1, k2, k3;
    reg [63:0] kc0, kc1;
    reg [31:0] hc, hs;
    always @(posedge clk) begin
        s0_v <= in_valid & ~rst;
        s0_op <= in_op; s0_sg <= in_sign; s0_val <= in_val;
        for (k0 = 0; k0 < 2 * D; k0 = k0 + 1) begin
            kc0 = hconst(k0);
            p0[k0] <= kc0[47:32] * fold[15:0];
            p1[k0] <= kc0[47:32] * fold[31:16] + kc0[63:48] * fold[15:0];
        end
    end
    always @(posedge clk) begin
        s1_v <= s0_v;
        s1_op <= s0_op; s1_sg <= s0_sg; s1_val <= s0_val;
        for (k1 = 0; k1 < D; k1 = k1 + 1) begin
            kc1 = hconst(k1);
            hc = p0[k1] + {p1[k1], 16'h0000} + kc1[31:0];
            kc1 = hconst(k1 + D);
            hs = p0[k1 + D] + {p1[k1 + D], 16'h0000} + kc1[31:0];
            s1_ic[k1] <= hc[31:32-W];
            s1_is[k1] <= hs[31:32-W];
            s1_g[k1]  <= hs[31-W];
        end
    end

    // ---------------- S2: read; S3: write back / capture
    reg         s2_v, s2_op, s2_sg, s3_v, s3_op, s3b_v, s3b_op;
    reg [VW-1:0] s2_val;
    reg [W-1:0] s2_ic [0:D-1];
    reg [W-1:0] s2_is [0:D-1];
    reg         s2_g  [0:D-1];
    reg         s3_g  [0:D-1];
    reg         s3b_g [0:D-1];
    always @(posedge clk) begin
        s2_v <= s1_v; s2_op <= s1_op; s2_sg <= s1_sg; s2_val <= s1_val;
        s3_v <= s2_v; s3_op <= s2_op;
        s3b_v <= s3_v; s3b_op <= s3_op;
        for (k2 = 0; k2 < D; k2 = k2 + 1) begin
            s2_ic[k2] <= s1_ic[k2]; s2_is[k2] <= s1_is[k2]; s2_g[k2] <= s1_g[k2]; s3_g[k2] <= s2_g[k2];
            s3b_g[k2] <= s3_g[k2];
        end
    end

    wire [CW-1:0] cap_c [0:D-1];
    wire [CW-1:0] cap_s [0:D-1];
    genvar r;
    generate
        for (r = 0; r < D; r = r + 1) begin : row
            // delta for this row: +val into C; +-val into S by hash sign xor transfer sign
            wire [CW-1:0] dv = {{(CW-VW){1'b0}}, s2_val};
            mvs_bank #(.W(W), .CW(CW)) bc (
                .clk(clk), .rd_v(s2_v), .rd_addr(s2_ic[r]), .is_upd(s2_v & ~s2_op), .delta(dv), .value(cap_c[r]),
                .clr(clr), .clr_addr(clr_addr));
            mvs_bank #(.W(W), .CW(CW)) bs (
                .clk(clk), .rd_v(s2_v), .rd_addr(s2_is[r]), .is_upd(s2_v & ~s2_op),
                .delta((s2_g[r] ^ s2_sg) ? (~dv + 1'b1) : dv), .value(cap_s[r]), .clr(clr), .clr_addr(clr_addr));
        end
    endgenerate

    // ---------------- S4..S6: min of C, signed median of S, R = max(0, M - |I|)
    // S3c: register the captured counters, so forwarding, add and negate are not in one clock
    reg [CW-1:0] cs3c [0:D-1];
    reg [CW-1:0] cc3c [0:D-1];
    reg          g3c  [0:D-1];
    reg s3c_v;
    integer k5;
    always @(posedge clk) begin
        s3c_v <= s3b_v & s3b_op;
        for (k5 = 0; k5 < D; k5 = k5 + 1) begin
            cs3c[k5] <= cap_s[k5]; cc3c[k5] <= cap_c[k5]; g3c[k5] <= s3b_g[k5];
        end
    end
    // S4: signed values, all ten pairwise comparisons, first level of the min
    reg signed [CW-1:0] sv [0:D-1];
    reg [CW-1:0] c4 [0:D-1];
    reg s4_v;
    always @(posedge clk) begin
        s4_v <= s3c_v;
        for (k3 = 0; k3 < D; k3 = k3 + 1) begin
            sv[k3] <= g3c[k3] ? -$signed(cs3c[k3]) : $signed(cs3c[k3]);
            c4[k3] <= cc3c[k3];
        end
    end
    // rank of element i = number of elements that sort before it (ties broken by index);
    // the median of five is the element of rank 2
    wire [D-1:0] before [0:D-1];
    genvar i, j;
    generate
        for (i = 0; i < D; i = i + 1) begin : rk
            for (j = 0; j < D; j = j + 1) begin : cmpj
                if (j == i) assign before[i][j] = 1'b0;
                else if (j < i) assign before[i][j] = (sv[j] <= sv[i]);
                else assign before[i][j] = (sv[j] < sv[i]);
            end
        end
    endgenerate
    reg [D-1:0] is_med;
    reg signed [CW-1:0] sv5 [0:D-1];
    reg [CW-1:0] m01, m23, m4r;
    reg s5_v;
    integer k4;
    always @(posedge clk) begin
        s5_v <= s4_v;
        for (k4 = 0; k4 < D; k4 = k4 + 1) begin
            is_med[k4] <= (before[k4][0] + before[k4][1] + before[k4][2] + before[k4][3] + before[k4][4]) == 3'd2;
            sv5[k4] <= sv[k4];
        end
        m01 <= (c4[0] < c4[1]) ? c4[0] : c4[1];
        m23 <= (c4[2] < c4[3]) ? c4[2] : c4[3];
        m4r <= c4[4];
    end
    // S6: select the median and finish the min; S7: |I| and R
    reg signed [CW-1:0] i6;
    reg [CW-1:0] m6;
    reg s6_v;
    always @(posedge clk) begin
        s6_v <= s5_v;
        i6 <= is_med[0] ? sv5[0] : is_med[1] ? sv5[1] : is_med[2] ? sv5[2] : is_med[3] ? sv5[3] : sv5[4];
        m6 <= (m01 < m23) ? ((m01 < m4r) ? m01 : m4r) : ((m23 < m4r) ? m23 : m4r);
    end
    wire [CW-1:0] ai6 = i6[CW-1] ? -i6 : i6;
    always @(posedge clk) begin
        q_valid <= s6_v & ~rst;
        q_m <= m6;
        q_i <= i6;
        q_r <= (m6 > ai6) ? m6 - ai6 : {CW{1'b0}};
    end
endmodule


// One row of counters in block RAM with read-modify-write and forwarding.
// Read address at S2; the RAM output is registered twice (RAM output register, then fabric) so the
// adder starts from a register; add and write at S4. An operation can miss the writes of the two
// operations just ahead of it, so both are forwarded, the newer first. 'value' is the counter
// after this operation (for a query: the current counter).
module mvs_bank #(parameter W = 12, parameter CW = 32) (
    input  wire          clk,
    input  wire          rd_v,
    input  wire [W-1:0]  rd_addr,
    input  wire          is_upd,
    input  wire [CW-1:0] delta,
    output wire [CW-1:0] value,
    input  wire          clr,
    input  wire [W-1:0]  clr_addr
);
    reg [CW-1:0] mem [0:(1<<W)-1];
    integer n;
    initial for (n = 0; n < (1<<W); n = n + 1) mem[n] = {CW{1'b0}};

    reg [CW-1:0] rd_q, rd_q2;
    reg [W-1:0]  a3, a4;
    reg          u3, v3, u4, v4;
    reg [CW-1:0] d3, d4;

    // forwarding registers: p = write of the previous cycle, pp = the one before
    reg [W-1:0]  pa, ppa;
    reg [CW-1:0] pd, ppd;
    reg          pv, ppv;
    wire [CW-1:0] base = (pv && pa == a4) ? pd : (ppv && ppa == a4) ? ppd : rd_q2;
    wire [CW-1:0] nxt  = base + d4;
    assign value = u4 ? nxt : base;

    always @(posedge clk) begin
        rd_q <= mem[rd_addr];                 // synchronous read (old data on a same-cycle write)
        if (clr) mem[clr_addr] <= {CW{1'b0}};
        else if (v4 & u4) mem[a4] <= nxt;
        rd_q2 <= rd_q;
        a3 <= rd_addr; u3 <= is_upd; v3 <= rd_v; d3 <= delta;
        a4 <= a3; u4 <= u3; v4 <= v3; d4 <= d3;
        pv <= v4 & u4 & ~clr; pa <= a4; pd <= nxt;
        ppv <= pv; ppa <= pa; ppd <= pd;
    end
endmodule
