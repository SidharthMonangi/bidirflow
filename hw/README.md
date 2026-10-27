# Hardware version of the sketch core

`mvs_core.v` is the update and query path of one Matched-Volume Sketch (a Count-Min array C and a
Count-Sketch array S, depth 5, 32-bit counters) in synthesisable Verilog, with the counters in
on-chip block RAM. It accepts one operation per clock with no stalls:

- **update** `(key, sign, value)`: `C[r][h_r(key)] += value`, `S[r][h'_r(key)] += g_r(key)·sign·value`
- **query** `key`: `M = min_r C`, `I = median_r g_r·S`, `R = max(0, M − |I|)`

Read-modify-write hazards (an update that reads a counter the two operations ahead of it are still
writing) are resolved by forwarding, so back-to-back updates of one key are exact. Row hashes are
multiply-add-shift on the folded key, `h = (A·(key_hi ⊕ key_lo) + B) mod 2^32`.

| Check | Result |
|---|---|
| ModelSim, 20,996 operations from real transfers (976 queries) | 0 mismatches against `model.py`, 1 operation per clock |
| Same test with either forwarding path removed | 128 / 102 mismatches (the test sees hazards) |
| Lattice ECP5-85, width 2^12 (Yosys + nextpnr) | 77.6 MHz (74.4–77.6 over three seeds), timing closed at 75 MHz |
| Resources | 80 / 208 block RAMs, 30 / 156 multipliers, 4,938 / 83,640 LUTs, 3,344 flip-flops |
| Wash-pair AP with the hardware arithmetic (integer counters, log weights in 1/16, these hashes), width 2^17 | 0.952 ± 0.020 vs 0.963 ± 0.020 in software |

At 75 MHz one core performs 75 million sketch updates per second, about 350 times the Python
detector's rate. The full detector needs about 30 MiB of counters, more than this device's
3.7 Mbit of block RAM: it fits FPGAs with UltraRAM or HBM, or runs at a smaller width.

```sh
sh hw/run.sh          # vectors -> ModelSim -> Yosys -> nextpnr
python hw/model.py quality
```

## Running it on a board

`mvs_top.v` puts the core behind a USB serial link (UART, 1 Mbaud). The PC loads a batch of up to
2,048 operations into on-chip memory, the board runs the whole batch at **one operation per clock at
75 MHz**, counts the clocks it took, and sends the query results back. `host.py` streams the 20,996
test operations from real transfers in 11 such batches and checks every result against the
bit-exact model, and that each batch took exactly one clock per operation.

| Board | FPGA | Files | Status |
|---|---|---|---|
| ULX3S 85F / 45F | Lattice ECP5 | `boards/ulx3s/` | bitstream built with the open-source flow; 77.8 / 80.2 MHz after routing (timing met at 75 MHz), 41 block RAMs, 30 multipliers |
| Arty A7-35T, Basys 3 | Xilinx Artix-7 | `boards/xilinx/` | Vivado script and pin files; needs Vivado (free edition), not built here |
| ULX3S 12F / 25F | Lattice ECP5 | — | too few multipliers (28; the hash stage needs 30) |

Whole design (UART, buffers, core) simulated in ModelSim with a host testbench that speaks the same
protocol bit by bit: all 20,996 operations in 11 batches, every batch exactly one clock per
operation, 976 of 976 query results equal to the model (`tb_mvs_top.v`). The core alone still passes its
own test unchanged (`tb_mvs_core.v`).

**Steps once you have a board**

1. Build the bitstream:
   - ULX3S: `sh hw/boards/ulx3s/build.sh 85k` (or `45k`) → `hw/build/ulx3s/bidirflow_ulx3s_85k.bit`
   - Arty / Basys 3: `vivado -mode batch -source hw/boards/xilinx/build.tcl -tclargs arty` (or `basys3`)
2. Plug the board in by USB and program it:
   - ULX3S: `openFPGALoader -b ulx3s hw/build/ulx3s/bidirflow_ulx3s_85k.bit` (from the OSS CAD Suite) or `fujprog`
   - Arty / Basys 3: Vivado Hardware Manager → Open target → Program device
3. Find the port and run the test:
   ```sh
   pip install pyserial
   python hw/model.py vectors --w 10 --n 20000
   python hw/host.py ports            # the board shows up as an FTDI USB-serial port, e.g. COM6
   python hw/host.py test --port COM6
   ```
   Expected: `PASS: the board matches the bit-exact model at one operation per clock`.
   `python hw/host.py test --port emu` runs the same script against a software copy of the board.

LEDs: 0 heartbeat (about 1 Hz), 1 busy, 2 toggles on every received byte, 3 last batch lost no clock.
The serial link (about 25,000 operations per second) only loads and reads the buffers; the sketch
itself runs at the full clock inside each batch.
