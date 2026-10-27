// Digilent Arty A7 / Basys 3 (Xilinx Artix-7, 100 MHz oscillator, FTDI USB-serial):
// MMCM to 75 MHz, sketch core behind the UART.
module top_xilinx (
    input  wire       clk100,
    input  wire       uart_rx,       // from the PC into the FPGA
    output wire       uart_tx,       // from the FPGA to the PC
    output wire [7:0] led
);
    wire clk_fb, clk_mmcm, clk, locked;
    // VCO = 100 MHz * 9 = 900 MHz, output = 900 / 12 = 75 MHz
    MMCME2_BASE #(.CLKIN1_PERIOD(10.0), .DIVCLK_DIVIDE(1), .CLKFBOUT_MULT_F(9.0), .CLKOUT0_DIVIDE_F(12.0)) mmcm (
        .CLKIN1(clk100), .CLKFBIN(clk_fb), .CLKFBOUT(clk_fb), .CLKOUT0(clk_mmcm), .LOCKED(locked),
        .RST(1'b0), .PWRDWN(1'b0),
        .CLKFBOUTB(), .CLKOUT0B(), .CLKOUT1(), .CLKOUT1B(), .CLKOUT2(), .CLKOUT2B(), .CLKOUT3(), .CLKOUT3B(),
        .CLKOUT4(), .CLKOUT5(), .CLKOUT6());
    BUFG bufg (.I(clk_mmcm), .O(clk));

    reg [7:0] por = 0;
    always @(posedge clk) if (!locked) por <= 0; else if (!por[7]) por <= por + 1'b1;

    mvs_top #(.W(`HW_W), .AW(11), .CLK_HZ(75_000_000), .BAUD(1_000_000)) top (
        .clk(clk), .rst(~por[7]), .rx(uart_rx), .tx(uart_tx), .led(led));
endmodule
