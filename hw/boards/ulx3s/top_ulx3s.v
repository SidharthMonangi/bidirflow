// ULX3S (Lattice ECP5, 25 MHz oscillator, FTDI USB-serial): PLL to 75 MHz, sketch core behind the UART.
module top_ulx3s (
    input  wire       clk_25mhz,
    input  wire       ftdi_txd,      // from the PC (FTDI TXD) into the FPGA
    output wire       ftdi_rxd,      // from the FPGA to the PC
    output wire [7:0] led,
    output wire       wifi_gpio0     // keep the ESP32 from resetting the board
);
    wire clk, locked;
    // yowasp-ecppll -i 25 -o 75: VCO 600 MHz
    (* FREQUENCY_PIN_CLKI="25" *)
    (* FREQUENCY_PIN_CLKOP="75" *)
    (* ICP_CURRENT="12" *) (* LPF_RESISTOR="8" *) (* MFG_ENABLE_FILTEROPAMP="1" *) (* MFG_GMCREF_SEL="2" *)
    EHXPLLL #(
        .PLLRST_ENA("DISABLED"), .INTFB_WAKE("DISABLED"), .STDBY_ENABLE("DISABLED"), .DPHASE_SOURCE("DISABLED"),
        .OUTDIVIDER_MUXA("DIVA"), .OUTDIVIDER_MUXB("DIVB"), .OUTDIVIDER_MUXC("DIVC"), .OUTDIVIDER_MUXD("DIVD"),
        .CLKI_DIV(1), .CLKOP_ENABLE("ENABLED"), .CLKOP_DIV(8), .CLKOP_CPHASE(4), .CLKOP_FPHASE(0),
        .FEEDBK_PATH("CLKOP"), .CLKFB_DIV(3)
    ) pll (
        .RST(1'b0), .STDBY(1'b0), .CLKI(clk_25mhz), .CLKOP(clk), .CLKFB(clk), .CLKINTFB(),
        .PHASESEL0(1'b0), .PHASESEL1(1'b0), .PHASEDIR(1'b1), .PHASESTEP(1'b1), .PHASELOADREG(1'b1),
        .PLLWAKESYNC(1'b0), .ENCLKOP(1'b0), .LOCK(locked));

    reg [7:0] por = 0;                       // hold reset until the PLL has locked for 255 clocks
    always @(posedge clk) if (!locked) por <= 0; else if (!por[7]) por <= por + 1'b1;

    assign wifi_gpio0 = 1'b1;
    mvs_top #(.W(`HW_W), .AW(11), .CLK_HZ(75_000_000), .BAUD(1_000_000)) top (
        .clk(clk), .rst(~por[7]), .rx(ftdi_txd), .tx(ftdi_rxd), .led(led));
endmodule
