# Lightshow: handoff notes for Claude

Windows desktop app (Python 3.10+, PyQt6, pyserial) that runs DMX uplights through an
**Enttec DMX USB Pro**. The owner (Max) uses it for live events. Read this before changing
anything; README.md is the user-facing guide.

## Current goal

An upcoming multi-room event. Each room is a **zone** with its own look, all running at once.
From the client's brief:

| Zone | Look |
|---|---|
| Bar | Winter rustic (navy, hunter green, gold, white). Leaning **golden**; tuned on the day. No bright blue or bright green. |
| Hexed area | Purple + turquoise |
| Red hallway | Solid red |
| Cat in the Hat hallway | Alternating red and white |

There will be more lights than DMX addresses. Max saves addresses by **setting several
physical lights to the same address** (they mirror). The app models one address block
as one fixture entry. Alternating or chase looks need at least 2 address groups per zone.

## Architecture

```
main.py               creates DMXOutput, Show(config.json), Engine; starts engine; opens MainWindow
core/fixtures.py      FIXTURE_TYPES (channel layouts), Fixture (one address block), channel_values()
core/renderers.py     ZoneSettings (a zone's look), MODES, one Renderer class per mode, HOLIDAY_PRESETS
core/show.py          Zone, Show: zones, grandmaster, address validation, transitions, render_frame(), save/load
core/engine.py        thread: every 25 ms  show.render_frame() -> dmx.set_frame()
core/dmx_output.py    Enttec Pro serial protocol, send thread ~40 Hz, blackout frame on disconnect
gui/main_window.py    QTabWidget: "Main" dashboard + one tab per zone; 50 ms UI timer; debounced save
gui/dashboard.py      connection, grandmaster, Start All, Blackout All, Add Zone, ZoneCard (live dots + dimmer)
gui/zone_page.py      lights list + look editor with draft/pending/Apply, Start/Stop, rename/delete
gui/widgets.py        color swatches, FixtureDialog, BulkAddDialog, TransitionDialog
gui/theme.py          dark theme: color tokens, palette, the one app stylesheet, set_prop(), dot_icon()
```

Flow: the GUI edits Zone/Show objects under `show.lock` (an RLock). The engine thread
renders every zone into one fresh 512-byte frame each tick. Channels no fixture uses stay 0,
and fully stopped zones output all zeros (including 10-ch dimmer channels). Renderers are
built from a frozen `ZoneSettings`, so a look change means a new renderer. That lets a zone
cross-fade by rendering old and new and blending them (`Zone._transition` / `Zone.render`).

Time base everywhere is `time.monotonic()`.

## Rules that must stay true

These are decisions Max made. Don't change them without asking.

- **Channel layouts come from the Rockville manuals, not the GDTF file.**
  - Rockwedge 6-ch: R, G, B, **White, Amber**, Purple.
  - BestPar 50 6-ch: same.
  - BestPar 50 10-ch: Dimmer, R, G, B, W, A, Purple, Strobe, Function, Speed. Strobe, Function and Speed are held at 0.
  - `profiles/Rockville@Rockwedge@1.0.1.gdtf` swaps White/Amber and is **wrong**. It's kept only for reference.
- **Colors** are 6-tuples `(r, g, b, a, w, uv)` everywhere. `Fixture.channel_values()` maps them to each model's channel order.
- **Brightness = min(zone dimmer, grandmaster).** The zone dimmer is a ceiling; the grandmaster can only pull it down. Zone 100% + GM 80% gives 80%; GM back to 90% gives 90%. Zone 50% + GM 80% gives 50%. Models with a `dim` channel dim through it; others scale their color channels.
- **Confirmation policy:**
  - Zone dimmers and the grandmaster: instant, no confirmation.
  - Starting a stopped zone, or Start All: no confirmation, fades in over `START_FADE_SECONDS` (3 s).
  - **Blackout All**: instant hard cut, no confirmation.
  - Stopping one zone: confirms via `TransitionDialog` (hard cut or fade N s).
  - Editing a **running** zone's look (mode, colors, fade/hold, chase, speed, presets): the edit goes into a draft and waits as "pending" until **Apply**, which confirms with hard cut or fade. **Discard** reverts the draft.
  - Editing a **stopped** zone's look: saves immediately, with no dialog.
  - Fixture edits (add, remove, address, move): setup actions, applied immediately.
- **Addresses never overlap across zones** in the app. Sharing an address happens on the physical lights.
- `config.json` is the saved show (format v2: zones, settings, dimmers, grandmaster). It's **gitignored** because it's per-venue. Writes are atomic (`.tmp` then replace). An unreadable file is renamed `config.json.broken` and the app starts empty. A pre-zones file (old format) loads as an empty show; Max approved this.
- When packaged as an exe, `config.json` lives next to the exe (`main.py`, `sys.frozen`).
- The Enttec keeps repeating the last frame it got, so `DMXOutput.disconnect()` sends a blackout frame first. Keep that.

## Styling

Dark theme with a warm amber accent (`gui/theme.py`, applied in `main.setup_app`). Widgets don't
set their own colors: they get a `role` property (`primary`, `go`, `danger`, `ghost`, `card`,
`pill`, `muted`, `section`, ...) that the stylesheet targets. For properties that change on the
50 ms timer (pill state, Start/Stop button), use `theme.set_prop()`, which only re-polishes on
change. Color swatches are the exception: they style themselves with their own color.

## Running and verifying

There is **no test suite in the repo** and no hardware in the cloud. Prove changes headless:

```bash
pip install -r requirements.txt
python -m compileall -q main.py core gui
```

- Core logic: build a `Show` on a temp path, then call `render_frame(now, dt)` and inspect the returned bytes. Pass explicit times; don't sleep.
- GUI: set `QT_QPA_PLATFORM=offscreen` (on Linux, PyQt6 may need system libs such as `libegl1`/`libxkbcommon`).
  - Construct `MainWindow(show, dmx, engine)` and drive the methods directly.
  - Monkeypatch `TransitionDialog.ask`, `QMessageBox.*` and `QInputDialog.*` so dialogs don't block.
  - `widget.grab().save('x.png')` gives a screenshot. Set `QT_QPA_FONTDIR` to a font folder, or text renders as boxes.
  - If `libEGL.so.1` is missing and apt is unavailable, a stub works for offscreen: compile a tiny
    `.so` exporting the `egl*` symbols Qt imports (each returning 0) and point `LD_LIBRARY_PATH` at it.
  - Use `main.setup_app(app)` so screenshots get the real theme.
- `serial` can be stubbed with a fake module when pyserial isn't installed. `DMXOutput` only needs `serial.Serial` and `serial.tools.list_ports.comports`.

Anything touching real lights or the real Enttec is **unverified until Max tests it on hardware**. Say so when reporting.

## Build and release

`.github/workflows/build.yml` runs on every push to `main`. It uses Windows + Python 3.11 + PyInstaller, builds a one-file `Lightshow.exe`, and uploads it as the `Lightshow-windows` artifact. Tags `v*` also publish a GitHub Release. `run.bat` runs the app from source: it creates `.venv` on first run.

## Working with Max

- Discuss design first when he says so, and wait for "start coding".
- Commit in logical steps. **Ask before pushing**; he approves each push.
- After a push, check that the Actions build succeeds.
- He prefers short, direct answers.

## Known gaps / ideas not done

- Only one DMX universe (one Enttec, 512 channels). A second interface/universe isn't supported.
- Hardware: about 32 devices per DMX line. Big rigs need a splitter and termination; that's not a software issue.
- Starting a new transition while one is mid-fade restarts from the current target, so there's a small jump.
- Strobe uses the first color swatch; there's no separate strobe color picker.
