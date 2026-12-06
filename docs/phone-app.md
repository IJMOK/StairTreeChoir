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

## Never answering itself (6 Dec 2026)

The first live WhatsApp message started a reply loop: about 90 replies in 20 s before the app was
stopped. WhatsApp puts our own reply back into the conversation's notification with the phone's user as
the sender ("You"), and retitles the notification "You". Three guards now:

- **InboxListener.fromOther**: a message counts only if its sender isn't the notification's messaging
  user, the self display name or "You". Each message is keyed by its own sender, and de-duplicated by
  time + text, never by the notification title.
- **ReplyGuard.echo**: text we replied with in the last 10 minutes is never treated as a new message.
- **ReplyGuard.rate**: at most one message per sender every 30 s, 5 per sender an hour and 40 an hour in
  all; anything over is dropped and logged, not sent to the add-on and not answered.

If it ever loops again: `adb shell cmd notification disallow_listener
uk.stairtree.inbox/uk.stairtree.inbox.InboxListener` and `adb shell am force-stop uk.stairtree.inbox`
stop it at once (`allow_listener` turns it back on).

