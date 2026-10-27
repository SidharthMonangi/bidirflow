// 8N1 UART receiver and transmitter. DIV = clock frequency / baud rate (at least 4).

module uart_rx #(parameter DIV = 75) (
    input  wire       clk,
    input  wire       rx,
    output reg  [7:0] data,
    output reg        valid          // one-clock pulse when a byte has been received
);
    reg [2:0]  sync = 3'b111;        // two-flop synchroniser plus edge history
    reg [15:0] cnt = 0;
    reg [3:0]  bitn = 0;
    reg        busy = 0;
    reg [7:0]  sh = 0;
    always @(posedge clk) begin
        sync  <= {sync[1:0], rx};
        valid <= 1'b0;
        if (!busy) begin
            if (sync[2:1] == 2'b10) begin            // falling edge: start bit
                busy <= 1'b1;
                cnt  <= DIV + DIV / 2 - 1;           // sample data bit 0 in the middle of its period
                bitn <= 0;
            end
        end else if (cnt != 0) begin
            cnt <= cnt - 1'b1;
        end else if (bitn == 8) begin                // middle of the stop bit
            busy <= 1'b0;
            if (sync[2]) begin
                data  <= sh;
                valid <= 1'b1;
            end
        end else begin
            sh   <= {sync[2], sh[7:1]};
            bitn <= bitn + 1'b1;
            cnt  <= DIV - 1;
        end
    end
endmodule

module uart_tx #(parameter DIV = 75) (
    input  wire       clk,
    input  wire       start,         // one-clock pulse with data; ignored while busy
    input  wire [7:0] data,
    output reg        tx = 1'b1,
    output reg        busy = 1'b0
);
    reg [15:0] cnt = 0;
    reg [3:0]  bitn = 0;
    reg [8:0]  sh = 0;
    always @(posedge clk) begin
        if (!busy) begin
            if (start) begin
                busy <= 1'b1;
                tx   <= 1'b0;                        // start bit
                sh   <= {1'b1, data};                // data bits LSB first, then the stop bit
                cnt  <= DIV - 1;
                bitn <= 0;
            end
        end else if (cnt != 0) begin
            cnt <= cnt - 1'b1;
        end else if (bitn == 9) begin
            busy <= 1'b0;
        end else begin
            tx   <= sh[0];
            sh   <= {1'b1, sh[8:1]};
            bitn <= bitn + 1'b1;
            cnt  <= DIV - 1;
        end
    end
endmodule
