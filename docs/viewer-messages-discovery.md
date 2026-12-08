# Viewer messages: discovery (5 Dec 2026)

Rob's handoff plan ("Stair Tree Choir: Viewer Messages Plan") was written against an older version of
this repo. This page records what was checked against the repo as it is now, and what changed in the plan
as a result. The revised plan is [viewer-messages.md](viewer-messages.md).

## What the old plan assumed, and what is true now

| Old plan | Now | Source |
|---|---|---|
| Pi 5 is the FPP master, Pi Zero remotes, pair kits (2 trees each) | FPP 10.4 on the **Pi 3** at 192.168.0.220; each tree is an ESP32 running WLED, fed DDP over Wi-Fi. Pair kits were replaced on 20 Oct 2026. | CLAUDE.md §2 |
| Message service on the Pi 5 under systemd | The Pi 5 is the **Home Assistant** host (HAOS) at 192.168.0.100, so the service is an HA **add-on** (Rob, 5 Dec 2026) | memory of the HA migration, 10 Nov 2026 |
| Discover each face's node layout and phoneme set | Already in CLAUDE.md §3: 92 nodes per tree (276 channels), mouth groups `mouth_wide` 60-68, `mouth_small` 69-73, `lip` 74-80, eyes 81-92; phonemes rest, MBP, etc/E/L, FV, AI, O, U/WQ. Six slots, 1,656 channels. | CLAUDE.md §2, §3; data/tree-layout.json |
| Add Piper with 1-2 voices | Six character voices already exist (data/voices.json: Holly, Ivy, Noel, Jingle, Bramble, Pip; ElevenLabs, Piper fallback) and tools/skit.py turns a script into audio, lyric timing and an arrangement. **Rob, 5 Dec 2026: viewer messages use the phone's Google voices instead** (TTS on the phone). | data/voices.json, tools/skit.py |
| Build an .fseq from mouth cues | Nothing in the repo writes an .fseq today: songs and skits are rendered by xLights. tools/check_render.py reads FSEQ v2 (zstd). A small v2 writer is new work (phase 4). | tools/check_render.py |
| Phone has a SIM with WhatsApp registered | **No SIM.** WhatsApp needs one number that can receive a code once. See the options in viewer-messages.md. | Rob, 5 Dec 2026 |
| Phone reachable over USB | Done: adb + scrcpy on the PC, wireless debugging paired, phone reserved at 192.168.0.92. See [phone.md](phone.md). | 5 Dec 2026 |

## Still to look up (phase 5, read-only, outside show hours)

- The FPP 10.4 command for "play this next, after the current item" (`/api/commands` on the player). Candidates
  to check: *Insert Playlist After Current*, *Insert Playlist Immediate*.
- How a message slots between songs in the existing schedule (fpp/site-a/schedule.json and the playlists
  tools/gen_site_config.py makes), so it never lands in an announce skit or the silent loops.
- FPP's audio format for media (the skits are 22,050 Hz mono WAV from tools/skit.py; Google TTS writes 24 kHz).
