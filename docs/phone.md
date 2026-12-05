# The message phone (Pixel 8a)

The Pixel 8a with the broken screen is the inbox for [viewer messages](viewer-messages.md). Its screen is
unusable, so it is driven from the PC with **scrcpy** (the phone's screen in a window, mouse and keyboard).

| | |
|---|---|
| Address | 192.168.0.92, reserved on the Zyxel as `pixel-8a-inbox` |
| Wi-Fi MAC | e8:d5:2b:1d:14:de, the phone's own (randomisation turned off for The_Sorting_Hat, 5 Dec 2026) |
| Android | 17 |
| SIM | none (see "WhatsApp without a SIM" in viewer-messages.md) |
| Stay awake | on (Developer options) |

## Tools on the PC

Installed with winget on 5 Dec 2026: `Google.PlatformTools` (adb) and `Genymobile.scrcpy`. Use the
platform-tools adb only; two different adb servers fight each other. In PowerShell:

```
$env:ADB = "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\Google.PlatformTools_Microsoft.Winget.Source_8wekyb3d8bbwe\platform-tools\adb.exe"
& $env:ADB devices -l
```

## Connecting

**USB** (simplest): plug in with a good data cable (a bad one gave `error: closed` on every command).
The PC is authorised, so it just appears. Then `scrcpy` (it picks up `$env:ADB`).

**Wi-Fi**: wireless debugging is paired with the PC. Its port changes whenever wireless debugging
restarts (reboot, Wi-Fi drop), so find it first:

```
& $env:ADB connect 192.168.0.92:<port>      # port from Settings → Developer options → Wireless debugging
scrcpy -s 192.168.0.92:<port>
```

With the phone also on USB, the current port is `adb shell getprop service.adb.tls.port`.

The house has more than one access point on The_Sorting_Hat. Wireless debugging is trusted per access
point, so after the phone roams to a new one it may ask again: tick *Always allow on this network* in scrcpy.

**Pairing again from scratch** (new PC, or after *Revoke authorisations*): on the phone, *Pair device with
pairing code*, then run it yourself straight away; the box closes, and the code dies, within about a minute:

```
& $env:ADB pair 192.168.0.92:<pairing port> <6-digit code>
```

## Still to set up on the phone

- WhatsApp (needs a number once), Tasker, Google's UK English offline voices (*Settings → System →
  Languages → Text-to-speech output*), screen lock None, the 80% charge limit.
- Then over adb: keep WhatsApp and Tasker out of battery optimisation
  (`adb shell dumpsys deviceidle whitelist +com.whatsapp`, `+net.dinglisch.android.taskerm`).
