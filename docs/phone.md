# The message phone (Pixel 8a)

The Pixel 8a with the broken screen is the inbox for [viewer messages](viewer-messages.md). Its screen is
unusable, so it is driven from the PC with **scrcpy** (the phone's screen in a window, mouse and keyboard).

| | |
|---|---|
| Address | 192.168.0.92, reserved on the Zyxel as `pixel-8a-inbox` |
| Wi-Fi MAC | e8:d5:2b:1d:14:de, the phone's own (randomisation turned off for The_Sorting_Hat, 5 Dec 2026) |
| Android | 17 |
| SIM | none: WhatsApp was registered on 6 Dec 2026 with the B818's SIM moved into the phone for the code (a voice call; SMS was refused), then the SIM went back to the router. WhatsApp runs over Wi-Fi |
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

**Fixed port**: with the phone on USB, `adb tcpip 5555`, then `adb connect 192.168.0.92:5555`. That
port survives Wi-Fi drops and access-point changes, but not a reboot (repeat it over USB). Wireless
debugging itself switches off when Wi-Fi drops or the phone reboots.

The house has more than one access point on The_Sorting_Hat. Wireless debugging is trusted per access
point, so after the phone roams to a new one it may ask again: tick *Always allow on this network* in scrcpy.

**Pairing again from scratch** (new PC, or after *Revoke authorisations*): on the phone, *Pair device with
pairing code*, then run it yourself straight away; the box closes, and the code dies, within about a minute:

```
& $env:ADB pair 192.168.0.92:<pairing port> <6-digit code>
```

## Apps

- **WhatsApp** 2.26.48.71, installed over adb from whatsapp.com's own APK (no Google account on the
  phone; signing certificate SHA-1 38:A0:F7:D5:05:FE:18:FE:C6:4F:BF:34:3E:CA:AA:F3:10:DB:D7:99 checked).
  Registered 6 Dec 2026: profile name "Stair Tree Choir", username @Stair_Tree_Choir reserved, contacts
  permission denied, notifications allowed (the Inbox app reads them). Rob sets the two-step PIN himself.
  If "Connecting..." hangs after the code, reopen WhatsApp. Battery optimisation off.
- **Stair Tree Inbox**, our relay app: [phone-app.md](phone-app.md). Battery optimisation off.

## Safe mode

On 5 Dec 2026 the phone came up in safe mode after the forced restarts (all installed apps disabled;
`adb shell dumpsys window policy | grep mSafeMode`). `adb reboot` cleared it. If it comes back on its own,
suspect a stuck volume-down button.

## Still to set up

Screen lock None and the 80% charge limit (scrcpy).
