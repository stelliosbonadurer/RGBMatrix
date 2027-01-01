# Connecting to the Evolvi RGB Raspberry Pi

Operator notes for the Pi on a home network. Replace `<user>` with the Pi account.
Service details: [web service](../operations/web-service.md),
[network fallback](../operations/network-fallback.md).

The Pi prefers Ethernet when a wired link has a local IPv4 address and otherwise
uses a saved Wi-Fi network. It runs its control service on port 8080. Use the hostname
first because LAN addresses normally come from DHCP and can change. Ethernet and
Wi-Fi may remain connected simultaneously; NetworkManager gives Ethernet the lower
default route metric, so traffic uses the cable while Wi-Fi remains a fallback.

## Quick connection

When your computer or phone is on the same network as the Pi:

```bash
ssh <user>@raspberrypi.local
```

Open the service in a browser:

```text
http://raspberrypi.local:8080
```

The home page shows what is running (with **Stop**), lists every managed program,
and holds the **Matrix settings** shared by all programs. Tapping a program opens its
own page, `/programs/<id>`. Wi-Fi provisioning remains available at `/setup`.

## Addresses by network

| Network or mode | Pi address | How to connect |
| --- | --- | --- |
| Home LAN (Ethernet or saved Wi-Fi) | Assigned by DHCP; may change | `ssh <user>@raspberrypi.local`, or the current IP |
| Phone hotspot (saved as a lower-priority network) | Assigned by the hotspot | `raspberrypi.local`, or the hotspot's connected-device list |
| Fallback setup AP, `Evolvi-RGB-XXXX` | `192.168.50.1` (fixed) | Join the Pi's SSID, then open `http://192.168.50.1:8080/setup` |

`XXXX` is the last four hex digits of the Pi's Wi-Fi MAC address. A router DHCP
reservation for that MAC is the simplest way to keep the LAN address stable.

## Finding the Pi when its DHCP address changes

Try the hostname before looking for an address:

```bash
ping -c 1 raspberrypi.local
ssh <user>@raspberrypi.local
```

On macOS, resolve the current IPv4 address with:

```bash
dns-sd -G v4 raspberrypi.local
```

Press Ctrl+C after an address appears. You can also look in the router or hotspot's
connected-device list for hostname `raspberrypi` or the Pi's MAC address.

After connecting over SSH, confirm the Pi's current addresses with:

```bash
hostname -I
nmcli -t -f GENERAL.CONNECTION,IP4.ADDRESS device show wlan0
nmcli -t -f GENERAL.CONNECTION,IP4.ADDRESS device show eth0
```

## Web and service checks

Check that the web service is reachable:

```bash
curl http://raspberrypi.local:8080/healthz
curl http://raspberrypi.local:8080/api/v1/network/status
curl http://raspberrypi.local:8080/api/v1/visualizations
```

On the Pi, inspect the services with:

```bash
systemctl status "rgb-matrix-web@$USER.service"
systemctl status "rgb-matrix-network@$USER.service"
systemctl status "rgb-matrix-recovery-button@$USER.service"
```

## Using the controls from a phone

Pairing is switched off for now (web-control-refactor M4, D-036): anyone who can open
`http://raspberrypi.local:8080` on the LAN has full visualization control, and the
pages have no pairing step. Changing Wi-Fi through `/setup` still needs the setup
password. Requests that come from another website are refused. A fuller security
update is planned; until then, use it only on a trusted network and never expose port
8080 to the internet.

**Program pages.** Each page shows the program's status, a **Launch**/**Terminate**
button, its options with help text, and a "Runs with" line showing the exact flags.
Edits stay on the phone until you press the button in the bar at the bottom:
**Launch with these settings** when the program isn't running, or **Send update**
while it runs, which relaunches it with your edits. **Discard** goes back to the
running values; **Reset to defaults** loads the configured defaults. If someone
relaunches the program from another phone while you have unsent edits, your edits
are kept and a banner offers to load the running settings. Launching a program stops
whatever was running first.

**Matrix settings.** The panel settings (brightness, size, chain/parallel, GPIO
mapping and slowdown, PWM, and the advanced ones) are shared by every program and
live in one place: the **Matrix settings** section on the home page. **Save** stores
them on the Pi; each program uses them at its next launch, so a running program says
"changed since launch" until it is relaunched. **Reset to Pi config values** fills
the form with the `matrix` block of the config file (then **Save**). Program pages
show the shared values read-only.

Evolvi Music's page adds the layer editor, scenes and saved layers, custom themes, the
noise-floor calibration, and Bluetooth phone controls; the Library
(`/library`) has the saved scenes, layers, and moods, and the themes.

The pairing code is still created at every boot and shown on the matrix by
Connection Info (the SSID, the controller IP and port, and the code), ready for when
pairing comes back. Print it from a terminal with:

```bash
ssh <user>@raspberrypi.local \
  "cd ~/rgb_Matrix && python3 -m matrix_controller.boot_code"
```

The switch is `"access": {"require_pairing": false}` in the config file. Setting it to
`true` locks control again, but these pages can't pair yet, so control would then
need the API token.

## Changing launch defaults

The versioned administrator config is:

```text
~/rgb_Matrix/config/matrix-controller.json
```

It controls the access switch, the visualization interpreter, sudo policy, stop
timeout, boot visualization, shared matrix defaults, and each program's defaults. Matrix fields cover
the fixed native launch flags, including dimensions, chain/parallel counts, PWM,
brightness, GPIO mapping and slowdown, scan mode, color order, pixel mapping, row
addressing, multiplexing, panel type, and privilege dropping.

Edit the JSON over SSH, validate it, then restart the web service:

```bash
cd ~/rgb_Matrix
python3 -c 'from pathlib import Path; from matrix_controller.controller_config import load_controller_config; load_controller_config(Path("config/matrix-controller.json")); print("config ok")'
sudo systemctl restart "rgb-matrix-web@$USER.service"
```

The service refuses invalid JSON, unknown fields, unsupported versions, and values
outside the shared parameter contract. This file contains defaults, not arbitrary
shell commands or script paths. A program page sends its options with each launch
and never rewrites the file. Once matrix settings are saved from the home page, they
replace this file's `matrix` block for web launches (they live in
`/var/lib/rgb-matrix-controller/matrix-settings.json`); the block stays the
fallback and the **Reset to Pi config values** source. `launch_rgbmatrix.py` still
reads the block directly.

## Starting a visualization through the API

While pairing is switched off, state-changing API calls work without a token from
any LAN host. The permanent token stored on the Pi is still accepted, and is needed
for network administration and whenever pairing is switched back on. `led_*` values
are refused in `parameters`; they come from the saved matrix settings. Keep the token
private. This example reads it into a temporary shell variable without printing it:

```bash
RGB_MATRIX_TOKEN="$(ssh <user>@raspberrypi.local \
  'cat ~/.config/rgb-matrix-controller/api-token')"
```

Start the music visualizer:

```bash
curl -X POST http://raspberrypi.local:8080/api/v1/run \
  -H "Authorization: Bearer $RGB_MATRIX_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"visualization_id":"fft","parameters":{"theme":"ocean"}}'
```

Start the sorting visualizer:

```bash
curl -X POST http://raspberrypi.local:8080/api/v1/run \
  -H "Authorization: Bearer $RGB_MATRIX_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"visualization_id":"sorts","parameters":{"mode":"random"}}'
```

Stop the current visualization:

```bash
curl -X POST http://raspberrypi.local:8080/api/v1/stop \
  -H "Authorization: Bearer $RGB_MATRIX_TOKEN"
```

Clear the temporary token when finished:

```bash
unset RGB_MATRIX_TOKEN
```

## Using fallback setup Wi-Fi

If no saved network connects during boot, the Pi waits approximately 60 seconds and
then broadcasts `Evolvi-RGB-XXXX`. After losing a previously working LAN connection,
it waits approximately 120 seconds before entering fallback mode.

1. Join `Evolvi-RGB-XXXX` from the phone or laptop.
2. Open `http://192.168.50.1:8080/setup` exactly. Automatic captive-portal discovery
   is not guaranteed.
3. Select or enter the desired Wi-Fi network and submit its credentials.
4. Rejoin that normal Wi-Fi network after the Pi connects to it.
5. Open `http://raspberrypi.local:8080` or rediscover the DHCP address.

The setup Wi-Fi password is a generated `word-word-word` phrase, shown on the panel
(Connection Info) only while the setup AP is active. A local operator can also read it
on the Pi with:

```bash
sudo cat /var/lib/rgb-matrix-network/setup-passphrase
```

If the recovery button is wired, hold it for at least five seconds and release it to
force fallback mode. The button connects BCM GPIO 19 (physical pin 35) to ground
(physical pin 39). Activating it disconnects the Pi from its current Wi-Fi network.

## Troubleshooting

- `raspberrypi.local` works only when the client network supports mDNS. Use the router
  client list or the last known IP if it does not resolve.
- The laptop or phone must be on the same LAN as the Pi, or joined directly to the
  fallback `Evolvi-RGB-XXXX` network.
- Port 8080 must stay on a trusted LAN. Do not expose it directly to the internet.
- A 503 response immediately after restarting the network helper can be transient;
  retry after a few seconds.
- The FFT visualization still requires the configured audio input device to be
  attached and recognized by the Pi.
