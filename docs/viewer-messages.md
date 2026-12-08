# Viewer messages

People send the trees a message and the choir performs it between songs, as a little scene in the characters' voices. WhatsApp first;
SMS and a QR-code web form can use the same endpoint later. Discovery and what changed from Rob's
original plan: [viewer-messages-discovery.md](viewer-messages-discovery.md). The phone: [phone.md](phone.md).

## Decisions (Rob, 5 Dec 2026)

- The service runs as a **Home Assistant add-on on the Pi 5** (ha-addon/stair_tree_messages/).
- **Voices made on the phone**, by our own small app ([phone-app.md](phone-app.md)); no Tasker (no Google
  account on the phone). Google's voices sounded robotic, so (later on 5 Dec) **Kokoro** v1.0, the full
  model, run on the phone by sherpa-onnx: **one voice per character**, cast by Rob from auditions (below).
- **A message is a scene**: Holly announces it, one character reads it (taking turns), one or two react.
- **Rob gets a notification** (his phone only, `notify.mobile_app_pixel_8a`) when a message is held for him.
- **Auto-approve** once every filter passes; Rob can turn that off on the review page.
- **120 characters** at most; messages taken in **show hours only, 4pm to 9pm**.
- **Heavy-duty filtering** (below).

## How a message flows

```
WhatsApp on the Pixel 8a (192.168.0.92)
  └─ Stair Tree Inbox app: notification → POST /api/message {source, sender, text}  (X-Shared-Secret)
        ▼
Add-on on the Pi 5 (port 8099)
  ├─ show hours → rate limit → word filter → duplicate → queue full → AI check
  └─ reply {id, status, reply}; held → notification to Rob, who approves on the review page
        ▼
The app: sends `reply` back through WhatsApp's quick-reply; then (and every 15 s, for hand-approved ones)
  GET /api/audio-needed → the scene's lines {n, character, text, sid, speed, lang}
  └─ Kokoro speaks each line in its character's voice → POST /api/message/{id}/line/{n}
        ▼
Add-on (scene.py): joins the lines (beep filter, each character's pitch), a mouth track per tree
  (only the speaker's mouth moves) → .fseq v2 + WAV
  └─ upload to FPP (.220), insert after the current song                     (phase 5)
```

The phone only makes speech for approved text, so rejected messages are never spoken anywhere.

## The filters (viewer_messages/textfilter.py, moderation.py)

1. **Show hours**: outside 16:00-21:00 London time the sender is told the hours; nothing is stored.
2. **Rate limit**: one message per sender per 10 minutes, 3 a day. Senders are stored only as a keyed hash.
3. **Cleaning**: emoji and symbols dropped, invisible characters removed, ALL CAPS calmed down.
4. **Rules**: 120 characters; Latin letters only (so look-alike Cyrillic can't hide a word); no links,
   e-mail addresses, @handles or phone numbers; no words masked with `*` or `#`.
5. **Bad words** (viewer_messages/blocklist.txt, Rob can add to it), found as written, with leetspeak undone,
   repeated letters squeezed, by sound (phuk, kunt), spelt out (f u c k, f.u.c.k) and hidden inside other
   text (whatthefuck), with an allow list so Scunthorpe, Sussex and cockerels are fine. It is strict on
   purpose: "Dick Whittington" and "door knobs" are refused (approve those by hand).
6. **Duplicates** within 24 hours, and a full queue (20 waiting), are refused.
7. **AI check**: strict family rules: no innuendo, insults, teasing, private
   information, politics, scary or sad things, adverts, Father Christmas spoilers or attempts to give it
   instructions. **If the AI can't answer, the message is held for Rob, not played.**
   Google Gemini (`gemini_api_key`, model `gemini_model`, default gemini-3.5-flash-lite) on its free tier
   (Rob, 6 Dec 2026: no API credit to buy; a free key from Google AI Studio; on the free tier Google may use
   the messages to improve its products). If that key is blank, Claude (`anthropic_api_key`, needs credit).
   With neither, every clean message is held for Rob. Gemini's own safety block counts as a refusal.
   Don't turn `ai_moderation` off while `auto_approve` is on: messages would then pass on the word filter alone.

What the sender hears back is deliberately vague ("Sorry, the trees can't say that one"); the reason is
shown only on the review page.

## The review page

In Home Assistant's sidebar (*Tree messages*, via ingress, behind HA's login): every message, why it was
allowed or refused, Approve / Reject buttons, and the auto-approve switch. It refuses requests that don't
come through ingress, so it isn't open on the LAN.

## Phases

| Phase | What | Status |
|---|---|---|
| 0 Discovery | viewer-messages-discovery.md | done 5 Dec |
| 1 Phone | adb, scrcpy, wireless debugging, DHCP reservation .92, fixed MAC; WhatsApp installed (official APK, signature checked) | done; WhatsApp **registered 6 Dec** with the B818 SIM's number (voice-call code), profile "Stair Tree Choir", username @Stair_Tree_Choir reserved (usernames not live in WhatsApp yet) |
| 2 Service | add-on: API, filters, AI check, queue, review page, tests | live on the Pi 5, **0.6.0** (6 Dec): Gemini free tier as the AI check, held messages notify Rob's phone |
| 3 Speech | phone app: each scene line in its character's Kokoro voice, uploaded per line | done 5 Dec (full model, 4.5-11 s a scene) |
| 4 Lip-sync | text + loudness → mouth shapes → all 6 trees at 20 fps → FSEQ v2 (lipsync.py, render.py, fseq.py) | done; runs in the add-on |
| 5 Playback | playback.py: upload, Insert Playlist After Current, one at a time, tidy up | **live test passed 6 Dec** (messages #7, #8 played between Waiting loops, Rob watching); `fpp_enabled` on from 6 Dec |
| 6 Forwarding | phone app reads WhatsApp + replies | **done 6 Dec** after fixing a reply loop (see phone-app.md) |
| 7 Hardening | health checks (phone, service, FPP) in HA; phone battery/heat via adb | |

## The voices and the scene

Cast by Rob, 5 Dec 2026, from previews/auditions/ (data/voices.json, "kokoro"; sid = the speaker number
in sherpa-onnx's kokoro-multi-lang-v1_0, sorted voice names from af_alloy 0):

| Slot | Character | Kokoro voice | Speed | Pitch | Pronunciation |
|---|---|---|---|---|---|
| 1 (right) | Holly | bf_emma (21) | 0.95 | 0 | British |
| 2 | Ivy | bf_isabella (22) | 1.0 | 0 | British |
| 3 | Noel | bm_fable (25) | 0.95 | 0 | British |
| 4 | Jingle | am_puck (18) | 1.0 | +0.5 | American |
| 5 | Bramble | am_onyx (17) | 0.9 | −0.5 | American |
| 6 (left) | Pip | af_jessica (4) | 0.92 | +1.5 | American |

- The scene (viewer_messages/scene.py) is worked out from the message id and text alone, so the phone and
  the add-on agree without storing it. Reactions are warm and general, to suit any message.
- Pitch is applied on the add-on by resampling, so it also changes speed (Pip quicker, Bramble slower).
- Kokoro reads "Shh" as letters: scene.speakable() turns it (and "psst") into words.
- The int8 Kokoro model whines at 4.8 kHz (a fifth of 24 kHz); the phone now has the full model, and the
  add-on notches 4.8 and 9.6 kHz anyway.
- Phone timing: three lines in 7.7 s with the int8 model; the full model is slower (measure).

**Clearer outdoors (Rob, 7 Dec 2026: the voices were hard to follow in front of the choir).** Measured:
messages were ~5 dB quieter than the show's announcements (speech -20.4 vs -15.4 dBFS), and the pitch
shifts also sped voices up (Pip +3 semitones at speed 1.05 ran 25% fast). Now: speeds and pitches eased
(table above; every voice at or under 1.05x real time after pitching), the message itself read 10% slower
(READ_SLOW), nobody above 1.05 (MAX_SPEED), 0.4 s between lines, and scene.assemble() finishes with
`_for_outdoors`: 120 Hz high-pass, +4 dB presence at 3 kHz, speech to -15 dBFS like the announcements,
soft peak limit at -1 dBFS. Before/after of message #6: previews/voice-clarity/.
Our own lines use plain words only (7 Dec): Kokoro turns "Hmm", "Oh", "Ooh", "Aww" and "Shh" into odd
synthetic syllables (Rob: "the way the voice is generated"), so ANNOUNCE/REACT avoid them (scene.NOISES,
checked by a test). All the lines in their voices: previews/scene-lines/.

## Gemini voices (Rob, 7 Dec 2026: "Gemini sounds way better")

Kokoro is flat: no natural rise and fall. Gemini's speech generation (Interactions API, free tier) takes a
description of the character as a style, so the six now have Gemini voices (data/voices.json "gemini":
Holly Sulafat, Ivy Leda, Noel Sadaltager, Jingle Puck, Bramble Algenib, Pip Laomedeia) and the add-on
voices a scene itself (viewer_messages/voice_gemini.py), no phone involved:

- **Free tier = 10 requests a day per TTS model** (reset 08:00 UK). Two models, tried in turn:
  gemini-3.8-flash-tts then gemini-3.8-flash-lite-tts, so about 20 a day. A model that answers 429 rests
  until the time Google gives.
- **Fixed lines** (announcements, reactions: 17) come from a library: data/gemini-lines/ (made on the PC by
  `python -m tools.gemini_lines`, bundled into the add-on), then /data/gemini-lines/ on the Pi, which keeps
  any fixed line it had to voice live. File names hash the speaker and words, so editing a line re-voices it.
  Once the library is full, a message costs **one** request: about 20 Gemini messages a day.
- **Kokoro fallback, a scene at a time**: if Gemini can't voice it (quota, no internet, refusal), the phone
  voices the whole scene in Kokoro as before (it isn't offered the message while Gemini is trying).
  Never a mix within one scene. Gemini lines skip the Kokoro pitch shifts. Option `gemini_voices` (on).
- Tested 7 Dec on the PC through the add-on code: a 3-line scene voiced and rendered in 14.7 s
  (previews/gemini-scene-test/). On the free tier Google may use the text to improve its products.

## Lip-sync and playback (phases 4-5)

**No Rhubarb** (no ARM build for the add-on, and the words are already known): viewer_messages/lipsync.py
turns the text into the tree's mouth shapes letter by letter (digraphs first: th, sh, ee, oo...), measures
the WAV's loudness every 50 ms to find when the voice sounds and pauses, and spreads the shapes over the
sounding frames, vowels holding longer. render.py draws all six trees, a mouth track each, on the show's
channel map at the show's 50 ms frame: red mouth and white eyes as in the skits, a slowly breathing
green outline, independent blinks, a 0.4 s fade up and 0.6 s down. fseq.py writes uncompressed FSEQ v2,
checked by reading it back with tools/check_render.read_fseq. The WAV starts with the same 0.4 s of
silence as the fade-up, so voice and mouths start together.

**Playback** (playback.py, FPP calls in fpp.py, checked against FPP 10.4's source on GitHub, 5 Dec 2026):
- `POST /api/command {"command": "Insert Playlist After Current", "args": [playlist, "-1", "-1", "false"]}`.
  FPP holds **one** inserted playlist (a second insert replaces the first) and, if idle, starts it at once.
- So the worker sends one message at a time: upload `viewer-message-N.wav` (Music) and `.fseq` (Sequences),
  save playlist `Viewer message N` (one "both" item), insert, then watch `/api/fppd/status`
  (`current_playlist.playlist`, `current_sequence`) until it has played; then delete all three.
- Only in show hours, only while FPP is already **playing** a Show/Waiting/Village Special/Saturday
  Special playlist (never Waiting Asleep, announcements, Goodnight, Night, Morning or Countdown), never
  from idle. Not played within 15 minutes → held on the review page.
- Off unless the add-on option `fpp_enabled` is on (also `fpp_host`, `fpp_password`).

**Live test, 6 Dec 2026 (passed, Rob watching at the trees).** Message #8: WhatsApp 11:20:43 → Gemini
approved and the phone replied at once → scene voiced on the phone in 4.5 s → sent to FPP 11:20:53 →
played at 11:21:21 when the current Waiting loop ended (about 7 s) → back to Waiting 2; playlist and files
deleted from FPP. FPP does report the inserted playlist's name in `current_playlist`.

**Testing outside show hours** (what worked on 6 Dec):
1. Turn `input_boolean.choir_auto_power` **off** first. Otherwise HA's power-up script restarts fppd 4 min
   after power-up (its boot-race fix), which stops whatever is playing, and the power-down automation
   shuts the idle site down within 10 min.
2. Switch `switch.living_room_7` on directly. fppd then boots without MQTT (the boot race), so before
   handing back to HA restart it: `GET /api/system/fppd/restart` (admin, FPP_PASSWORD from .env).
3. Back up FPP's playlists (`/api/playlists`, `/api/playlist/<name>`; 6 Dec copy in
   Documents/xLights/Backup/fpp-before-message-test-20261206-1107).
4. Add-on options: `show_start` to now, `fpp_enabled` on, `fpp_password` set; `per_sender_gap_min` 0 to
   send several from one phone. Restart the add-on. Start the **Waiting** playlist (silent, ~1 min loops).
5. Afterwards put the options back, turn auto power on again; HA powers down the idle site safely.

## WhatsApp without a SIM

WhatsApp needs a number that can receive one code (SMS or a voice call) at registration; after that it
runs over Wi-Fi with no SIM. Options, best first:

1. **The Huawei B818's SIM** (Rob's choice, 5 Dec 2026). The home router's SIM is on Three and receives
   texts (159 in its inbox on 5 Dec), and its web page (192.168.0.1, admin login) has an SMS inbox. Register WhatsApp on the Pixel with that number and read the code there. Nothing to buy.
   (Check the SIM can receive SMS: some data-only SIMs can't; WhatsApp can also call, which a data
   SIM can't answer.)
2. **WhatsApp Business with a landline number**, verified by an automated voice call.
3. **Any borrowed or £1 PAYG SIM for ten minutes**: register, then take it out.
4. **No WhatsApp for now: the QR web form.** Same endpoint, no app or number needed; it needs a public
   address (a Cloudflare Tunnel or Tailscale Funnel), which is the plan's "later" item.

## Running it

```
.venv/Scripts/python -m pip install -r requirements-messages.txt
.venv/Scripts/python -m pytest -q tests/test_viewer_messages.py
python -m tools.addon_bundle      # copies viewer_messages/ into the add-on folder
```

Deploy (done 5 Dec 2026; repeat to update, bumping `version` in config.yaml): copy ha-addon/stair_tree_messages to the Pi 5's /addons
(Samba), *Settings → Add-ons → Add-on store → ⋮ → Check for updates*, install *Stair Tree Choir messages*, set
`shared_secret` and `gemini_api_key` in its options, start it. Check build.yaml's base image tag first
(unverified).
