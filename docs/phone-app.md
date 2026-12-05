# Stair Tree Inbox (the phone's relay app)

Replaces Tasker (Rob, 5 Dec 2026): the message phone has no Google account, and Tasker would also have
needed the paid AutoNotification plug-in to reply. This app is ~20 KB of plain Java in phone-app/ and does
four things:

1. reads WhatsApp notifications (one-to-one chats only; groups, summaries, WhatsApp's own notices and
   our own replies are skipped; nothing from before the app started)
2. POSTs `{source, sender, text}` to the add-on (`/api/message`, X-Shared-Secret)
3. sends the add-on's `reply` back through WhatsApp's own quick-reply action
4. if approved, speaks `speak` to a WAV with the phone's TTS (Google voices) and uploads it to
   `/api/message/{id}/audio`

Its status log (on its screen, and `adb logcat -s StairTreeInbox`) shows message ids and outcomes only,
never numbers or text.

## Build and install

```
python -m tools.build_phone_app --install
```

No Gradle: tools/build_phone_app.py runs aapt2, javac, d8, zipalign and apksigner from the SDK.
Toolchain on the PC (5 Dec 2026): Microsoft OpenJDK 21 (winget) and an SDK in C:\Users\User\Android\sdk
with platforms/android-36 and build-tools/36.1.0 (downloaded from Google's repository and checksummed;
the SDK's sdkmanager now forwards to a new `android` CLI that mangles package names on Windows).
The signing key is ~/.android/stairtree-inbox.jks, outside the repo: keep it, or updates won't install
over the existing app.

## Settings

On its screen (scrcpy), or over adb:

```
adb shell am start -n uk.stairtree.inbox/.MainActivity --es url http://192.168.0.100:8099 --es secret <secret> --es voice en-gb-x-gbb-local
```

The secret is in the repo's .env (gitignored). Grants done once over adb after install:

```
adb shell appops set uk.stairtree.inbox ACCESS_RESTRICTED_SETTINGS allow
adb shell cmd notification allow_listener uk.stairtree.inbox/uk.stairtree.inbox.InboxListener
adb shell dumpsys deviceidle whitelist +uk.stairtree.inbox
```

## Voices

Google's UK English voices on the phone, all working offline (5 Dec 2026): `en-gb-x-gba-local`,
`gbb`, `gbc`, `gbd`, `gbg`, `rjs` (each also has a `-network` version). Six voices for six trees, if a
message is ever given to one tree. Blank voice = the engine's UK English default. The voice test made a
112 KB WAV for a 40-character line.
