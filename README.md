# Lightshow

Desktop app for running color cycles and animations on DMX uplights through an
**Enttec DMX USB Pro**. Supported lights (set the light to the matching DMX mode):

| Model | Channels | Layout |
|---|---|---|
| Rockville Rockwedge (6-ch) | 6 | Red, Green, Blue, White, Amber, Purple |
| Rockville BestPar 50 (6-ch) | 6 | Red, Green, Blue, White, Amber, Purple |
| Rockville BestPar 50 (10-ch) | 10 | Dimmer, Red, Green, Blue, White, Amber, Purple, Strobe, Function, Speed |

In 10-channel mode the app dims through the light's own dimmer channel and
leaves strobe and the built-in functions off.

Pick the model when adding a light. Models are defined in `FIXTURE_TYPES` in
`core/fixtures.py`.

## Download and run (easiest)

1. Go to the **Releases** page of this repo and download `Lightshow.exe`.
   (Or open the **Actions** tab, pick the latest successful run, and download
   the `Lightshow-windows` artifact.)
2. Put it in its own folder and double-click it. Your show (zones, lights,
   looks) is saved to `config.json` next to the exe.

## Run from source

Requires Python 3.10+ from [python.org](https://www.python.org/downloads/).

Double-click `run.bat`. The first run creates a `.venv` folder and installs the
dependencies; later runs start straight away.

Or manually:

```
py -3 -m pip install -r requirements.txt
py -3 main.py
```

## Using it

The **Main** tab is the dashboard; every zone also gets its own tab.

1. **Connect:** plug in the Enttec, click **Refresh**, pick its COM port, click
   **Connect**. (Not sure which port? Device Manager → Ports (COM & LPT) →
   "USB Serial Port".)
2. **Zones:** click **+ Add Zone** for each area (Bar, Red Hallway, ...).
3. **Lights:** on a zone's tab, use **+ Add Light** / **+ Add Multiple**. Each
   entry is one DMX address; physical lights set to the same address act as one
   (handy for saving addresses). Addresses can't overlap across zones.
4. **Look:** pick a mode (Color Cycle, Rainbow, Strobe, Candle, Police,
   Fireworks), colors, fade/hold, speed, or a preset.
5. **Start** a zone from its tab, or **Start All** on the dashboard.

**Live changes:** while a zone is running, edits to its look wait as "pending"
until you press **Apply**, which asks for a **hard cut** or a **fade** (old look
blends into the new one). Stopping a zone asks the same way.
Starting a zone (or Start All) needs no confirmation: it fades in over 3 seconds.
**Blackout All** is instant: no confirmation, no fade.
Edits to a stopped zone save straight away.

**Dimmers:** each zone has a dimmer (on its card and its tab) and there's a
**Grandmaster** on the dashboard. Both change instantly. A zone's dimmer is its
maximum; the grandmaster only pulls it lower. Zone at 100% + grandmaster 80% →
80%. Zone at 50% + grandmaster 80% → 50%.

The cards on the dashboard show each light group's current color live, even
with no interface connected.

## Making a release

Every push to `main` builds the exe (downloadable from the Actions run).
To publish it on the Releases page, push a version tag:

```
git tag v1.0.0
git push origin v1.0.0
```
