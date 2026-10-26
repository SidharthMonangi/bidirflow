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
