# Test checklist

Tick-box checks for the build in [build-guide.md](build-guide.md). Print one sheet per tree, box and site, and write the readings in the blanks. If a check fails, stop and fix it before going on: most of these protect an ESP32 or a string of pixels.

Limits come from [electronics/README.md](../electronics/README.md), [electronics/site-wiring.md](../electronics/site-wiring.md) and [CLAUDE.md](../CLAUDE.md). Where no pass limit is decided it says **TBC (Rob)**.

## A. Per tree board (bench, before pixels)

Tree no. ____  Board no. ____  Date ____

- [ ] 74AHCT125 sits in a DIP-14 socket, notch to the right (towards R1)
- [ ] Mini560 is the fixed 5V version
- [ ] All joins in [connections.md](../electronics/connections.md) made and ticked off

With the ESP32, U1 and the Mini560 not yet plugged in or powered:
- [ ] 12V is not shorted to 5V or GND
- [ ] 5V is not shorted to GND
- [ ] No 12V on the board: it reaches only the Mini560's IN pads, by wire from the Wagos

Power-up on the bench supply, 12V, current limit 200mA, **ESP32 not yet fitted**:
- [ ] Mini560 output: ____ V (pass: 5.0V plus or minus 0.1V)
- [ ] At J2.19 (the ESP32's 5V pin): ____ V (same pass)
- [ ] At U1.14 (socket pin 14): ____ V (same pass)
- [ ] Every reading is in range, so the ESP32 may go in

With U1 and the ESP32 fitted (antenna end left):
- [ ] ESP32 LED lights
- [ ] Current at 12V: ____ mA (pass: under 150mA)
- [ ] WLED joins Wi-Fi: hostname `stairtree-____`, IP 192.168.0.____
- [ ] USB is not connected while the 12V is on
- [ ] Data line (JD DATA) stays low through a power-up, with no random flash on the pixels (R2 pull-down)

## B. Per tree after pixels

Tree no. ____

String and wiring:
- [ ] 92 disks glued in flush, bores clear of glue
- [ ] Pixels fitted in node order 1 to 92, clips snapped behind the disks, with the surplus 8 cut off and the end sealed
- [ ] xConnect wires identified with a meter: data is ____ (colour), +12V ____, GND ____
- [ ] Polarity checked before the string is connected through the Wagos and JD

First light (WLED solid colours):
- [ ] Solid red shows red, solid green shows green, solid blue shows blue
- [ ] Colour order that works: ____ (tree 1 is RGB, order 1; generator default is RGB)
- [ ] All 92 pixels light; none dark or flickering
- [ ] WLED brightness limiter rechecked for 12V pixels: setting ____

Order (xLights test chase to this tree's IP, DDP, 276 channels):
- [ ] The chase starts at node 1, base-right as you face the front
- [ ] It runs along the base to the left, up the left edge, over the apex and down the right edge (nodes 1 to 59)
- [ ] Mouth: wide arc 60 to 68, small arc 69 to 73, lip 74 to 80
- [ ] Eyes: 81 to 86 on the viewer's left, 87 to 92 on the viewer's right; 82 is the upper-left pixel of the left eye (quick check: light only 1, 81, 82 and 85, as on tree 10, 9 Dec 2026)
- [ ] Node order matches the xLights model (face rest: lip only; AI: lip plus wide arc; O: small plus wide arcs)

Power:
- [ ] Full white, all 92 pixels: ____ A at 12V (expected about 2.3A)
- [ ] Voltage at the tree box at full white: ____ V
- [ ] Wires and Wagos only slightly warm after 10 minutes at full white

## C. Per box (tree box and site box)

Box: tree ____ / site ____

- [ ] Heat-set inserts straight and tight; screws pull down without stripping
- [ ] Lid cord is seated in its groove, not twisted, and its butt joint is superglued
- [ ] Lid screws tightened evenly (1 on a tree box, 8 on a site box)
- [ ] Each gland is tight on the flex's outer sleeve (flex outer diameter under 8mm)
- [ ] All glands point down; nothing enters on a face that takes rain
- [ ] 3mm drip hole is open
- [ ] RP-SMA bulkhead is tight and the antenna points up (tree box)
- [ ] The box is on four 10mm spacers and four 4 × 40 wood screws (tree box); the hook caught along the plate's top edge and the cover's rim down on the plate all round
- [ ] The SP17 plug under the shelf ends above the tree's bottom edge (tree box)
- [ ] Three sockets per tree, each tight on the edge with 2 × 4 × 16 screws in the back leg; display stands on, a pole through each, four caps pegged; the tree doesn't creep along its poles when pushed
- [ ] PSU hood (site box): S-400-12 input switch on **230V** before the hood went on; inlet earth to FG under 0.1Ω (meter, plug earth pin to the PSU case under 1Ω); every mains tab in an insulated crimp; the hood's two M4 × 6 screws in with washers, no longer; the inlet's fuse is T4A

Rain and soak test of at least one box. **TBC (Rob):** the repo does not give a duration or method. A suggestion is an hour under a hose or watering can, from above and the sides.
- [ ] Box fully built with cables in its glands
- [ ] Test started ____, finished ____
- [ ] Inside dry afterwards: board, Wagos and the lid rim
- [ ] Water found at: ____
- [ ] Cord still seated after the test

## D. Per site

Site ____  Trees ____  Player ____

Mains and fuses:
- [ ] Mains reaches only the PSU's input terminals, under their printed cover; never a printed box
- [ ] The site's one mains lead goes to an RCD-protected outdoor socket, with a 3A plug fuse
- [ ] RCD test button trips it: ____
- [ ] PSU output with no load: ____ V (12V nominal)
- [ ] A 3A blade fuse on every tree run and the player, and a 2A on the router
- [ ] A 3A fuse sits on the player feed
- [ ] Every run's SP17 plug: red to + on the same pin as the tree box's SP16 socket (meter it before plugging in); gland nut tight on the sheath
- [ ] The wiring matches this site's table in [site-wiring.md](../electronics/site-wiring.md)

Site load, all trees at full white with the player running. WLED's limiter should hold each tree to about 2.1A; this checks it does:

| Site | PSU | Expected | Measured |
|---|---|---|---|
| A (6 trees) | S-400-12, 33A | 14.1A | ____ A |
| B (4 trees) | LRS-150-12, 12.5A | 10.9A | ____ A |
| C, D (2 trees) | LRS-100-12, 8.5A | 6.7A | ____ A |

- [ ] One tree at full white draws no more than about 2.1A (the limiter works on DDP frames)
- [ ] The PSU is within its rating, and the box isn't hot after 30 minutes with the lid shut

Voltage at the far tree (all trees white):

| Tree | Run (m) | Flex | Voltage at the tree | Expected |
|---|---|---|---|---|
| ____ | ____ | ____ mm² | ____ V | about 11.5V on 5m of 0.75mm² |
| ____ | ____ | ____ mm² | ____ V | |

- [ ] Far tree is above ____ V. **TBC (Rob):** the pass limit. The design expects about 11.5V and calls that fine for 12V pixels.
- [ ] Any run over about 7m uses 1.5mm² flex

Network:
- [ ] Router has the same SSID, password and subnet as the other sites; subnet ____ (expected 192.168.0.x, the home network)
- [ ] Every tree answers at its address from data/sites.json (192.168.0.(220+NN) at every site) and keeps it after a power cycle
- [ ] Pi is on the router by Ethernet
- [ ] **Frame timing:** every tree of the site streaming a fast mouth sequence, each at its real distance from the router, for ____ minutes. Dropped or late frames seen: ____. **TBC (Rob):** how to measure it. The M0 plan is to watch for them, and WLED's Info page shows realtime mode and the sender's IP.
- [ ] Mouths stay in step with the audio
- [ ] If it jitters, note the tree and the distance, and decide about ESPixelStick FPP Remote (needs SD-equipped ESP32s)

Audio and player:
- [ ] Pi supply at its input: ____ V (at least 4.9V under load; no under-voltage warning in FPP's status)
- [ ] FPP has one DDP output per tree: right IP, start channel of its slot, 276 channels
- [ ] Slot-to-tree mapping matches `data/sites.json`
- [ ] USB sound card selected as the FPP audio output
- [ ] Audio test plays through the XH-M541 and both speakers (left and right) with no hum or crackle
- [ ] Volume set for the site: ____ (a quieter level after 20:00 is proposed in [show-night.md](show-night.md))
- [ ] XH-M541 is not hot after 10 minutes

## E. Show

- [ ] The sequence plays from FPP (not from the PC), with audio
- [ ] Every tree uses all four mouth shapes and rests on the lip in instrumentals
- [ ] Eyes blink
- [ ] Only the trees arranged to sing move their mouths
- [ ] Sync offset: play the **Sync Test** playlist (FPP Status page; not scheduled) and watch from where the audience stands. Part 1 (green outlines): which tree's mouth looks in time with the clicks? Slot 1 is the right-most tree, slots 1-6 open 0, 50, 100, 150, 200, 250 ms early. Part 2 (blue): the same, reversed (slot 1 is 250 ms early). Part 1 slot ____ (= ____ ms), part 2 slot ____ (= ____ ms). Put the agreed lead in `data/sync.json` (`mouth_lead_ms`), then rewrite the timing tracks (`xl_timing add ... --replace`, xLights closed) and re-render ([tools/sync_test.py](../tools/sync_test.py))
- [ ] The Waiting loop plays and its one-minute pieces follow each other without a flicker ([show-night.md](show-night.md) "The silent loops")
- [ ] Schedule starts the show: set ____ (16:00 is proposed), started ____
- [ ] After the Goodnight the Night loop starts by itself, dim, with no dark gap
- [ ] Lights out from Home Assistant: the scene playing finishes, Lights Out plays, the trees go dark and stay dark; time from lights out to dark ____ (at most ~1 min 20 s)
- [ ] Backstop: with no lights out, the Night loop stops gracefully at 23:30 and the trees are dark by 23:32
- [ ] Morning: HA starts it at the alarm; lights out stops it the same way (Morning Lights Off, then dark)
- [ ] After a power cut, the player and trees come back and the schedule carries on. **TBC (Rob):** nothing in the repo says whether FPP is set to resume.
- [ ] One whole evening runs without a dropout or anything overheating
- [ ] Spares are on site: fuses, an ESP32, a 74AHCT125, a Mini560, spare pixels

Signed off ____  Date ____
