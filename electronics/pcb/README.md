# Milled tree controller PCB v3 (6-up, PrintNC: a 30° V-bit, a 1mm drill, a 1mm end mill, a 2mm end mill)

The protoboard circuit on single-sided 1.5mm FR4, for trees 8, 11, 12, 13 and 14 plus one spare (Rob, 8 Dec 2026: the v1 boards don't solder well, so all five get new ones).

**v3 cuts the copper with a 30° V-bit with a 0.2mm tip** in place of the tired 1mm end mill. A V-bit cuts a groove 0.2 + 0.54 × depth wide: 0.25 at 0.1 deep. Nets are 0.45 apart (two passes each), so:
- the 2.54-pitch pads grow from 1.5 to **2.0 wide**, and the **rings double, 0.25 → 0.5**;
- the GND pour reaches everywhere, so **v2's wire link W1 is gone**;
- every GND pad keeps its **thermal relief**: a trench with one or two 1.2mm spokes, so the solder stays on the pad and the pour doesn't soak up the heat;
- **four test points** (5V, GND, IO16, OUT) take a spare header pin each, standing up on the component side;
- **labels are grooved into the copper**, reading the right way on the side you solder: 5V, GND, IO16, OUT, the C1 "+", "ANT ←" and "V3";
- the V-bit **spots every hole** before the drill, so the drill starts dead centre in the pad.

The drilling, the 2mm cut-out and the 6mm facing are unchanged (Rob: "the speeds and feeds were good"). The 1mm end mill only opens out JD's and the fixing holes' pilots, light cuts.

**No height map.** A V-bit's groove changes width with depth, and there's no probing on the PrintNC. So the design is checked with the sheet up to 0.05 lower or higher than Z0, as well as exactly level, and cam/0b pauses over 9 points for a paper check before cutting.

**What stays the same as the protoboard:**
- the 70 × 50 outline;
- the four fixing holes (Ø2.2, 2mm in from each edge, so the box's M2 standoffs fit);
- the ESP32, U1 and Mini560 in exactly the same holes, so the tree box and its fit checks don't change.

Everything in this folder comes from `tools/gen_pcb.py` (`make all`, or `python -m tools.gen_pcb`). Change the generator, not the files.

> **Double-sided clad: clear the component side last.** The holes aren't plated and the parts sit on the plain side, so copper left there would join every pin together. `cam/5_clear_component_copper_6mm.nc` skims it off with a 6mm end mill, last, one cut-out board at a time (step 11 below). Single-sided board skips that step.

## Files

| File | What |
|---|---|
| `cam/0_air_frame.nc` | Spindle off. Traces the job's footprint (148 × 162) 5mm above the sheet, so you can check it sits on the copper clad |
| `cam/0b_flatness_check.nc` | **Spindle off, V-bit in.** Stops 0.1 above Z0 over 9 points and pauses at each: slide a sheet of printer paper under the tip |
| **`cam/1_isolation_vbit.nc`** | **V-bit.** Isolation passes, the labels, then a spot at every hole centre, all 6 boards (~81 min) |
| **`cam/2_drill_1mm_twist.nc`** | **1mm twist drill.** Every 1.0 hole, plus a 1.0 pilot in each JD and fixing hole; pecks of 0.5 to 2.1 deep (~16 min) |
| **`cam/3_bore_1mm.nc`** | **1mm end mill.** Opens the pilots out to JD 1.4 and the fixing holes 2.2 (~7 min) |
| **`cam/4_outline_2mm.nc`** | **2mm end mill.** Cuts the 6 boards out (~7 min) |
| `cam/5_clear_component_copper_6mm.nc` | **Double-sided clad only, last. 6mm end mill.** One cut-out board at a time, component side up: skims 90 × 70 (the board + 10mm all round), 0.12 deep (~1 min a board) |
| `board-component-side.svg` | **Assembly drawing:** where every part goes (component side, antenna end left) |
| `board-copper-side.svg` | The copper as milled, with the V-bit's centre lines |
| `panel.svg` | The panel as it sits on the machine, with X0 Y0 marked |
| `gerber/` | Bottom copper, outline and Excellon drill (component view), for a Gerber viewer |
| `checks.md` | Design rules, plus the G-code re-read and checked against the netlist, at three sheet heights |

## What you need

- FR4, 1.5mm, at least **150 × 165**. Double-sided is fine: clear the component side last (step 10). The panel is 144 × 158 (2 across, 3 up, 4mm between boards); the cut-out reaches 2mm past it.
- Double-sided tape under the **whole** sheet, rolled flat: the V-bit needs the copper within 0.05 of level everywhere. Face the spoilboard under the panel first if it isn't flat.
- A sheet of ordinary printer paper (about 0.1 thick) for the flatness check.
- For the finish: a Scotch-Brite pad, IPA, and **chemical tin** (e.g. MG Chemicals 421) or rosin flux dissolved in IPA.
- **A 30° V-bit with a 0.2mm tip** for the copper. Check the tip under a loupe: a chipped tip cuts wide.
- A 1.0mm flat end mill for JD's and the fixing holes (the tired one is fine for these light cuts).
- A 2.0mm flat 2-flute carbide end mill for the cut-out.
- Double-sided clad: a 6mm flat end mill for clearing the component side.
- 1.0mm twist drills (HSS or carbide) and a collet that holds one. There are 420 holes in FR4, which is abrasive, so have a spare.
- Dust extraction and a mask. FR4 dust is glass fibre.

## On the PrintNC

1. Tape the sheet down square to X and Y, milling copper up, and roll it flat.
2. **X0 Y0** = the bottom-left corner of the panel, about 2mm in from the sheet's bottom-left corner.
3. Run `0_air_frame.nc` and watch that the frame stays on the sheet.
4. **Fit the V-bit. Z0 = the top of the copper at the panel's centre** (the probe clip on the sheet works).
5. Run `0b_flatness_check.nc`. At each of the 9 stops slide the paper under the tip: a **light drag** is right. If it's loose, the sheet is low there; if it won't go in, the sheet is high. Press or re-tape it, touch off Z0 again and re-run until every point drags.
6. Run `1_isolation_vbit.nc`. It does board A first, at the bottom left. **Feed-hold after board A** and check:
   - every groove is cut through to dull FR4 all the way round (a loupe helps; the grooves are 0.25 wide);
   - with a meter, neighbouring ESP32 pads aren't joined, and 5V (the track round the edge) isn't joined to the GND pour;
   - if a groove is shiny copper in places, the sheet is high/low there: lower Z by 0.02 and re-run that board.
7. **Change to the 1mm twist drill.** Leave X0 Y0 alone; touch off Z0 on the copper again. Run `2_drill_1mm_twist.nc`. It drops into the V-bit's spots.
8. **1mm end mill**, touch off Z0 again, and run `3_bore_1mm.nc`.
9. **Change to the 2mm end mill**, touch off Z0 again, and run `4_outline_2mm.nc`.
10. Lift the boards off the tape and deburr the copper side flat with fine wet-and-dry on a flat block.
11. **Double-sided clad: clear the component side, one board at a time.** Fit the 6mm end mill.
    - Tape one board down **component side up** (milled copper on the tape), roughly square to X and Y.
    - Zero **X0 Y0 at its bottom-left corner, by eye**: the face runs 10mm past every edge, so anything within about 7mm, and a few degrees of twist, is fine. **Z0** = the top of that board.
    - Run `5_clear_component_copper_6mm.nc`. It plunges off the board's corner, in the air.
    - Check there's no copper left: no shiny streaks, and a meter shows open circuit between neighbouring holes. If the board sat low somewhere, lower Z0 by 0.05 and run it again.
    - Repeat for each board, re-zeroing X0 Y0 and Z0 on each.
12. **Finish the copper the same day** (the v1 boards' big lesson: bare copper oxidises and then won't take solder). Scrub with Scotch-Brite and IPA until it's bright pink, don't touch it, then either **chemical tin** it (a few minutes in the bath) or brush on rosin dissolved in IPA, which keeps the air off and acts as flux when you solder.

**Depth.** The V-bit cuts 0.1 deep, 0.25 wide. With the sheet 0.05 low it cuts 0.05 deep (0.227 wide, still through the 0.035 copper); 0.05 high, 0.15 deep (0.28 wide). The checks re-run the G-code at all three and the nets come out the same.

**G-code:** the same plain subset as your NX tread job, which ran on this machine: `%` wrapper, G21 G90 G17, G0/G1, G2 with I/J for the helical holes, M3 S18000 (S10000 for the drill)/M5, M30. One tool per file, so there's no M6, G43, G28 or canned cycles. `G04 P3` waits for the spindle: 3 seconds on LinuxCNC and grbl, but on Mach3 that P may mean milliseconds.

| Step | Spindle | Feed | Plunge | Depth |
|---|---|---|---|---|
| Isolation and labels (V-bit) | 18,000 | 300 | 60 | 0.1; passes 0.18 apart |
| Hole spots (V-bit) | 18,000 | | 60 | 0.4 (0.41 across) |
| 1.0 holes and pilots (twist drill) | 10,000 | | 100 (pecks of 0.5, out to 0.3 above the copper between) | 2.1 (1.5 board + 0.3 into the tape + 0.3 for the drill's point) |
| JD and fixing holes (end mill) | 18,000 | 150 (helix from the pilot) | 120 | 1.8 (1.5 board + 0.3 into the tape) |
| Cut-out (2mm end mill) | 18,000 | 450 | 60 | 1.0 per pass, 2 passes to 1.8 |
| Clearing the component side (6mm end mill), per board | 18,000 | 1,200 | 300, in the air | 0.12, lines 4.5 apart |

The cut-out takes two depths of half the 2mm cutter's diameter each. `CUT_STEPDOWN` and `CUT_FEED` in `tools/gen_pcb.py` change it. Every feed is a constant at the top of that file.

## The board

- Copper only on the underside. Parts go in from the plain side and are soldered on the copper. **No wires anywhere**: every join is a track (v2's W1 link is gone).
- **5V** (1.2 wide) goes up from the Mini560, along the top edge (TP 5V on it), down the USB end to J2.19, then along the bottom past C1 and C2 to U1.14.
- **IO16** (1.2) runs under the ESP32, round its antenna end past TP IO16 and R2, along under the J2 row and down into U1.2.
- **U1.3** runs between U1's two rows of pins, out past U1.1 to R1, then on to JD, and down to TP OUT.
- **GND** is the rest of the copper: the pour, one piece. **Every GND pad has a thermal relief**: a 0.45 trench round it with one or two 1.2 spokes into the pour. Pads closer together than 0.45 (U1's tied-off pins, the Mini560's OUT− pair) share one.
- **Nothing under 1mm of copper** except between label strokes. Pour narrower than that is cleared out.
- **Pads**: header and U1 pads are 2.0 × 2.4 on 1.0 holes, a 0.5 ring all round (v2: 0.25). Others are 2.4 round; JD 3.0 on 1.4.
- **Test points**: TP 5V (top edge), TP GND (left), TP IO16 (left of the ESP32) and TP OUT (below JD). Each is a 1.0 hole: solder in a single spare header pin, long end up on the component side, for a meter probe or a clip. They're clear of the ESP32's and Mini560's bodies.
- **Labels** are grooves in the pour that read the right way on the copper side: 5V, GND, IO16, OUT by the test points, "+" under C1's + pad, "ANT ←" under the ESP32 pointing at its antenna end, and "V3".
- **Unused pads** (most ESP32 pins, U1's 2Y, 3Y and 4Y) are islands of their own, so every ESP32 pin can be soldered for strength.
- **The ESP32 also fits turned 180°, which puts 5V on the wrong pins.** Antenna end left, seen from the component side: "ANT ←" on the copper side points to that end.
- Signal copper keeps 2.5mm from the fixing hole centres, so the standoffs' brass inserts only ever touch GND.

## Building one

Use **board-component-side.svg** for where the parts go. Otherwise follow [../README.md](../README.md) "Building and testing one board", skipping the underside joins.
- **Parts salvaged from the v1 boards** (Rob, 8 Dec 2026): desolder the ESP32 and U1 with braid or a pump pin by pin, adding fresh solder to each joint first so it flows; don't lever a pin until its joint is clear. A v1 pad that lifts doesn't matter: the part is what we're keeping. Check each salvaged ESP32 on USB (no 12V) before fitting it.
- **U1**: notch right. **ESP32**: antenna end left. **Mini560**: on its 90° header in the same four holes as before (OUT+ C4/C5 at the top, OUT− C8/C9).
- **R2** stands, either way round. **R1** lies flat.
- **C1** (100µF) has + at the bottom, on the 5V track: the "+" groove is under it on the copper side.
- **C2** (0.1µF) has its leads 7.62 apart. Bend them, and lean the body right, away from U1.
- **JD**: fit it with the wire entries facing the board's bottom edge.
- **Test points**: a spare header pin in each TP hole, long end up.
- Before fitting anything, meter 5V to GND (TP 5V to TP GND). They must be open. Then check the 5V rail on the bench supply before the ESP32 and U1 go in, as before.

## Checks (checks.md)

`tools/gen_pcb.py` checks the drawn copper:
- 1.0 between nets;
- signal copper 2.5 from the fixing holes and 0.5 from the edge;
- the rings;
- one GND pour.

Then it **re-reads the job's G-code** (files 1 to 4 in order). It sweeps each tool along its moves (the V-bit at the width it cuts at that depth), works out the copper and holes actually left on board A, and confirms:
- every net is one piece;
- no piece joins two nets;
- no floating scraps;
- the cutter never touches a pad or track;
- every hole is the right size;
- the board cuts out at 70.00 × 50.00 with the fixing holes 2.0 in.

The same G-code with the sheet 0.05 low (the V-bit cutting 0.227 wide) or 0.05 high (0.28 wide) keeps every net, adds no shorts, leaves no loose scraps and doesn't nick a pad. `tests/test_pcb.py` checks that the circuit is the protoboard's, that the ESP32, U1 and Mini560 are in their protoboard holes, that no file changes tool, and that the job runs isolation first and the drill before the end mill's deep cuts.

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

## v3 (8 Dec 2026): why, and what changed

Rob, 8 Dec 2026: trees 8, 11, 12, 13 and 14 all need boards, and the v1 boards "don't solder well". Tree 11 lit nothing until joints were reworked. Why:
1. **Bare copper, no tin or mask.** It oxidises in days and solder won't wet it. → v3 finishes the copper the day it's milled (chemical tin or rosin, step 12).
2. **GND pads straight into the pour** (v1). It soaks up the iron's heat: cold, grainy joints. → thermal reliefs (v2, kept).
3. **Thin rings and torn edges.** One 1mm pass left 0.25 rings and a tired cutter tore the copper, so pads lifted and tracks flaked. → the V-bit: 0.5 rings, clean 0.25 grooves.

v3 also adds the test points, the copper labels and the hole spots, and drops W1. Circuit unchanged (Rob chose test points only, not the data-line protection or a power LED).

Still open:
- **Mill board A, then feed-hold** and check the grooves at the panel's corners as well as the middle: that's the flatness showing.
- If the V-bit cuts cleanly at F300, it'll take more: F450 brings file 1 to about 55 min. Change `ISO_FEED`.
- The fixing hole inset, JD's pins in 1.4 holes and the header pins in 1.0 holes are as v2 (cut on the first panel).
