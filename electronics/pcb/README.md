# Milled tree controller PCB (6-up, PrintNC: a 1mm end mill, a 1mm drill, a 2mm end mill)

The protoboard circuit on single-sided 1.5mm FR4 for the last five trees, plus one spare. The copper is cut with one 1.0mm flat end mill, in one isolation pass round every copper area. There's only one of those end mills, so a 1.0mm twist drill does the small holes, and the job runs in the order that risks the end mill least: isolation first while it's sharp, then the drill, then the 1mm end mill opens out JD and the fixing holes, and a 2mm end mill, which won't snap at 1.8 deep, cuts the boards out.

**What stays the same as the protoboard:**
- the 70 × 50 outline;
- the four fixing holes (Ø2.2, 2mm in from each edge, so the box's M2 standoffs fit);
- the ESP32, U1 and Mini560 in exactly the same holes, so the tree box and its fit checks don't change.

**What changes:**
- **Pads.** A 1mm cutter needs 1mm between nets, so pads on 2.54 pitch are 1.5mm wide ovals.
- **Small parts move.** R1, R2, C1, C2 and JD sit where the tracks fit (see the assembly drawing).
- **Thinner board.** It's 1.5mm, 0.1mm thinner than the protoboard, so everything sits 0.1mm further from the cover.

Everything in this folder comes from `tools/gen_pcb.py` (`make all`, or `python -m tools.gen_pcb`). Change the generator, not the files.

> **Double-sided clad: clear the component side last.** The holes aren't plated and the parts sit on the plain side, so copper left there would join every pin together. `cam/5_clear_component_copper_6mm.nc` skims it off with a 6mm end mill, last, one cut-out board at a time (step 10 below), so the 1mm end mill isn't spent on it. Single-sided board skips that step.

## Files

| File | What |
|---|---|
| `cam/0_air_frame.nc` | Spindle off. Traces the job's footprint (148 × 162) 5mm above the sheet, so you can check it sits on the copper clad |
| **`cam/1_isolation_1mm.nc`** | **End mill.** Isolation and label, all 6 boards (~24 min) |
| **`cam/2_drill_1mm_twist.nc`** | **1mm twist drill.** Every 1.0 hole, plus a 1.0 pilot in each JD and fixing hole; pecks of 0.5 to 2.1 deep (~15 min) |
| **`cam/3_bore_1mm.nc`** | **End mill.** Opens the pilots out to JD 1.4 and the fixing holes 2.2 (~7 min) |
| **`cam/4_outline_2mm.nc`** | **2mm end mill.** Cuts the 6 boards out (~7 min) |
| `cam/5_clear_component_copper_6mm.nc` | **Double-sided clad only, last. 6mm end mill.** One cut-out board at a time, component side up: skims 90 × 70 (the board + 10mm all round), 0.12 deep (~1 min a board) |
| `board-component-side.svg` | **Assembly drawing:** where every part goes (component side, antenna end left) |
| `board-copper-side.svg` | The copper as milled, with the cutter's centre lines |
| `panel.svg` | The panel as it sits on the machine, with X0 Y0 marked |
| `gerber/` | Bottom copper, outline and Excellon drill (component view), for a Gerber viewer |
| `checks.md` | Design rules, plus the G-code re-read and checked against the netlist |

## What you need

- FR4, 1.5mm, at least **150 × 165**. Double-sided is fine: clear the component side last (step 10). The panel is 144 × 158 (2 across, 3 up, 4mm between boards); the cut-out reaches 2mm past it.
- Double-sided tape under the whole sheet, or at least under every board. The boards are cut free with no tabs.
- A 1.0mm flat 2-flute carbide end mill. A sharp one: a worn cutter tears the copper instead of cutting it.
- A 2.0mm flat 2-flute carbide end mill for the cut-out.
- Double-sided clad: a 6mm flat end mill for clearing the component side.
- 1.0mm twist drills (HSS or carbide) and a collet that holds one. There are 420 holes in FR4, which is abrasive, so have a spare.
- Dust extraction and a mask. FR4 dust is glass fibre.

## On the PrintNC

1. Tape the sheet down square to X and Y, milling copper up, and roll it flat.
2. **X0 Y0** = the bottom-left corner of the panel, about 2mm in from the sheet's bottom-left corner. **Z0** = the top of the copper. The copper conducts, so a probe clip on the sheet works.
3. Run `0_air_frame.nc` and watch that the frame stays on the sheet.
4. Run `1_isolation_1mm.nc` (end mill). It does board A first, at the bottom left. **Feed-hold after board A** and check:
   - every groove is cut through to dull FR4 all the way round;
   - with a meter, neighbouring ESP32 pads aren't joined, and 5V (the track round the edge) isn't joined to the GND pour.
5. **Change to the 1mm twist drill.** Leave X0 Y0 alone; touch off Z0 on the copper again. Run `2_drill_1mm_twist.nc`.
6. **Back to the 1mm end mill**, touch off Z0 again, and run `3_bore_1mm.nc`.
7. **Change to the 2mm end mill**, touch off Z0 again, and run `4_outline_2mm.nc`.
8. Lift the boards off the tape and deburr them.
9. Single-sided clad: done. Double-sided clad, step 10 first.
10. **Double-sided clad: clear the component side, one board at a time.** Fit the 6mm end mill.
    - Tape one board down **component side up** (milled copper on the tape), roughly square to X and Y.
    - Zero **X0 Y0 at its bottom-left corner, by eye**: the face runs 10mm past every edge, so anything within about 7mm, and a few degrees of twist, is fine. **Z0** = the top of that board.
    - Run `5_clear_component_copper_6mm.nc`. It plunges off the board's corner, in the air.
    - Check there's no copper left: no shiny streaks, and a meter shows open circuit between neighbouring holes. If the board sat low somewhere, lower Z0 by 0.05 and run it again.
    - Repeat for each board, re-zeroing X0 Y0 and Z0 on each.
11. Clean the copper with a Scotch-Brite pad and IPA. Flux or tin it straight away.

**Depth.** The isolation cuts 0.2 deep. A flat cutter cuts the same width at any depth, so a sheet up to about 0.15 lower than Z0 still gets cut through. The design also holds with a 0.95 or 1.05 cutter (checked, below).

**G-code:** the same plain subset as your NX tread job, which ran on this machine: `%` wrapper, G21 G90 G17, G0/G1, G2 with I/J for the helical holes, M3 S18000 (S10000 for the drill)/M5, M30. One tool per file, so there's no M6, G43, G28 or canned cycles. `G04 P3` waits for the spindle: 3 seconds on LinuxCNC and grbl, but on Mach3 that P may mean milliseconds.

| Step | Spindle | Feed | Plunge | Depth |
|---|---|---|---|---|
| Isolation and label | 18,000 | 350 | 60 | 0.2, one pass |
| 1.0 holes and pilots (twist drill) | 10,000 | | 100 (pecks of 0.5, out to 0.3 above the copper between) | 2.1 (1.5 board + 0.3 into the tape + 0.3 for the drill's point) |
| JD and fixing holes (end mill) | 18,000 | 150 (helix from the pilot) | 120 | 1.8 (1.5 board + 0.3 into the tape) |
| Cut-out (2mm end mill) | 18,000 | 450 | 60 | 1.0 per pass, 2 passes to 1.8 |
| Clearing the component side (6mm end mill), per board | 18,000 | 1,200 | 300, in the air | 0.12, lines 4.5 apart |

The cut-out takes two depths of half the 2mm cutter's diameter each. `CUT_STEPDOWN` and `CUT_FEED` in `tools/gen_pcb.py` change it. Every feed is a constant at the top of that file.

## The board

- Copper only on the underside. Parts go in from the plain side and are soldered on the copper, as on the protoboard. **No wires underneath**: every join is a track, except the one wire link W1 on the component side (v2, below).
- **5V** (1.2 wide) goes up from the Mini560, along the top edge, down the USB end to J2.19, then along the bottom past C1 and C2 to U1.14.
- **IO16** (1.2) runs under the ESP32, round its antenna end past R2, along under the J2 row and down into U1.2.
- **U1.3** runs between U1's two rows of pins, out past U1.1 to R1, then on to JD (1.2).
- **No copper under 1mm (v2).** Tracks are 1.2 wide. Any pour narrower than 1mm between two cuts is milled away completely by pocket passes, instead of being left as a finger that flakes. The checks measure the copper the G-code actually leaves.
- **GND** is the rest of the copper: the pour. **Every GND pad has a thermal relief (v2)**: a trench round it with one or two 1.2mm spokes into the pour. With no solder mask, that trench is the pad's edge, so the solder stays on the pad, and the pour doesn't soak up the iron's heat.
- **W1, a wire link (v2).** The 5V loop, IO16 and U1's two rows fence in the pour under the ESP32 (U1.1, C1−, C2−, JD's GND and J2.14). At 1mm rules no copper path in survives. v1 reached it only through a 0.84mm strip beside U1.14, which is just the kind of copper that flaked. W1 is two holes 6mm apart, left of R2's row, across the IO16 track: fit a resistor-lead offcut on the component side, lying flat.
- **Unused pads** (most ESP32 pins, U1's 2Y, 3Y and 4Y) are islands of their own, so every ESP32 pin can be soldered for strength. Two more ESP32 GND pins (J3.7, J2.14) join GND, which is harmless (and the ESP32 joins the two GND areas too, but don't rely on it: W1 does).
- **Rings are thin.** The header and U1 pads are 1.5 × 2.3 ovals on 1.0 holes. The copper ring is 0.25 across the row and on the outer side, more inwards. Don't overheat a pad, or it lifts.
- **The ESP32 also fits turned 180°, which puts 5V on the wrong pins.** Antenna end left, seen from the component side. A groove in the copper reads "ANT →" from the copper side, pointing to that end.
- Signal copper keeps 2.5mm from the fixing hole centres, so the standoffs' brass inserts only ever touch GND.

## Building one

Use **board-component-side.svg** for where the parts go; R1, R2, C1, C2 and JD have moved from the protoboard drawing. Otherwise follow [../README.md](../README.md) "Building and testing one board", skipping the underside joins.
- **U1**: notch right. **ESP32**: antenna end left. **Mini560**: on its 90° header in the same four holes as before (OUT+ C4/C5 at the top, OUT− C8/C9).
- **R2** stands, either way round. **R1** lies flat.
- **W1**: a bare wire (a resistor-lead offcut) in the two holes marked W1, lying flat. Fit it before the ESP32. Check GND continuity from JD's GND to the Mini560's OUT− afterwards.
- **C1** (100µF) has + at the bottom, on the 5V track.
- **C2** (0.1µF) has its leads 7.62 apart. Bend them, and lean the body right, away from U1.
- **JD**: fit it with the wire entries facing the board's bottom edge.
- Before fitting anything, meter 5V to GND (C1's two pads). They must be open. Then check the 5V rail on the bench supply before the ESP32 and U1 go in, as before.

## Checks (checks.md)

`tools/gen_pcb.py` checks the drawn copper:
- 1.0 between nets;
- signal copper 2.5 from the fixing holes and 0.5 from the edge;
- the rings;
- one GND pour.

Then it **re-reads the job's G-code** (files 1 to 4 in order). It sweeps each tool along its moves, works out the copper and holes actually left on board A, and confirms:
- every net is one piece;
- no piece joins two nets;
- no floating scraps;
- the cutter never touches a pad or track;
- every hole is the right size;
- the board cuts out at 70.00 × 50.00 with the fixing holes 2.0 in.

The same G-code checked as if cut by a 0.95 or a 1.05 cutter keeps every net and adds no shorts. `tests/test_pcb.py` checks that the circuit is the protoboard's, that the ESP32, U1 and Mini560 are in their protoboard holes, that no file changes tool, and that the job runs isolation first and the drill before the end mill's deep cuts.

## Still to check on the real parts

- **The fixing hole inset (2.0)** is the tree box's `pb_hole_in`. Nobody has measured it. Check one protoboard's hole centres (66 × 46 apart) before cutting.
- **JD's pins** in a 1.4 hole, and header pins in the 1.0 holes. Drill a scrap first if unsure.
- **C1's can** (assumed 6.3 dia, 2.5 lead pitch) clears R1. **R2** standing (10mm or so) clears the Mini560's lower end: the Mini560's exact footprint above the board isn't measured.

## First panel milled (reported 5 Dec 2026): what v2 changed

Rob's feedback on the first panel: the thinnest tracks and the slivers between isolation passes milled badly and the copper flaked off the FR4. With no solder mask, the pads also need clear edges so solder doesn't run along tracks or into the pour.

v2 (started 5 Dec 2026, `tools/gen_pcb.py`):
- **Minimum copper 1.0mm** (`MIN_CU`). Tracks went from 0.8 (5V) and 0.6 (signals) to 1.2. Pour narrower than 1.0 is pocketed out completely (`SLIVER`, `POCKET_STEP`). A new check measures the milled copper and fails on anything thinner.
- **Thermal reliefs on every GND pad** (`SPOKE_W` 1.2, up to `SPOKES` 2). A new check makes sure each one keeps at least one spoke.
- **Re-routed for the wider tracks.** The 5V right-hand run moved to x 66.6, IO16's run past R2 to x 16.1 and U1.3's run under U1 to y 7.85.
- **W1 wire link** (above), because the fenced-in GND can't be reached with 1mm copper.
- The isolation file is longer: about 34 min, was 24.

Still open:
- **The rings stay at 0.25mm.** The pads are 1.5 wide on the 1.0 drill, set by the 2.54 pitch and one 1mm cutter pass. Only a smaller drill (0.8) or a finer isolation cutter would make them wider. Be gentle with the iron on header and U1 pads.
- **Signal pads have no neck where a track joins them.** A neck would need copper under 1mm. If solder runs along the tracks, a dab of solder-resist pen or a strip of Kapton next to the pads would stop it.
- **Mill a test board first** and check the 1.2 tracks and the thermal spokes stay put.
