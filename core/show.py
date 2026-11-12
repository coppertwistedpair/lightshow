"""Zones, fixtures and the saved show file.

A Zone is a named group of fixtures running its own look. The Show owns all
zones, the grandmaster, address validation across the whole universe, and
builds the full DMX frame every engine tick.

Thread safety: the engine thread calls render_frame() while the GUI edits
zones, so every public method takes `self.lock`.
"""
import json
import os
import threading
import uuid

from core.fixtures import (
    Fixture, FIXTURE_TYPES, DEFAULT_FIXTURE_TYPE, DMX_CHANNELS, channel_count, max_start_address,
)
from core.renderers import ZoneSettings, make_renderer, BLACK

SHOW_FILE_VERSION = 2
START_FADE_SECONDS = 3.0  # starting a stopped zone always fades in, no confirmation


def screen_color(color):
    """Approximate on-screen RGB for a (r, g, b, a, w, uv) light color."""
    r, g, b, a, w, uv = (list(color) + [0] * 6)[:6]
    sr = r + a + w + uv * 0.45
    sg = g + a * 0.6 + w
    sb = b + w + uv
    return tuple(int(max(0, min(255, v))) for v in (sr, sg, sb))


class Zone:
    def __init__(self, name, zone_id=None):
        self.id = zone_id or uuid.uuid4().hex[:8]
        self.name = name
        self.fixtures = []
        self.settings = ZoneSettings()   # the look that is applied (pending edits live in the GUI)
        self.dimmer = 100                # 0..100, hard ceiling for this zone's brightness

        # Runtime only (not saved): what is playing and any cross-fade in progress
        self.current = None              # renderer, or None = dark
        self._fade_from = None           # renderer, or None = dark
        self._fade_start = 0.0
        self._fade_dur = 0.0
        self.preview = []                # on-screen RGB per fixture, updated every frame

    @property
    def running(self):
        return self.current is not None

    @property
    def fading(self):
        return self._fade_dur > 0

    def _transition(self, new_renderer, fade, now):
        if fade and fade > 0:
            # A new transition starts from whatever is playing now (the old target)
            self._fade_from = self.current
            self._fade_start = now
            self._fade_dur = float(fade)
        else:
            self._fade_from = None
            self._fade_dur = 0.0
        self.current = new_renderer

    def render(self, now, dt):
        n = len(self.fixtures)
        colors = self.current.render(now, dt, n) if self.current else [BLACK] * n
        if self._fade_dur > 0:
            w = (now - self._fade_start) / self._fade_dur
            if w >= 1.0:
                self._fade_dur = 0.0
                self._fade_from = None
            else:
                old = self._fade_from.render(now, dt, n) if self._fade_from else [BLACK] * n
                w = max(0.0, w)
                colors = [tuple(o + (c - o) * w for o, c in zip(oc, cc))
                          for oc, cc in zip(old, colors)]
        return colors

    def to_dict(self):
        return {'id': self.id, 'name': self.name, 'dimmer': self.dimmer,
                'settings': self.settings.to_dict(),
                'fixtures': [f.to_dict() for f in self.fixtures]}

    @staticmethod
    def from_dict(d):
        z = Zone(d.get('name', 'Zone'), d.get('id'))
        z.dimmer = max(0, min(100, int(d.get('dimmer', 100))))
        z.settings = ZoneSettings.from_dict(d.get('settings', {}))
        z.fixtures = [Fixture.from_dict(f) for f in d.get('fixtures', [])]
        return z


class Show:
    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        self.zones = []
        self.grandmaster = 100
        self.load_warning = None
        self._load()

    # ── Brightness ────────────────────────────────────────────────────────────

    def zone_level(self, zone):
        """Effective brightness 0..100: the zone dimmer is a ceiling, the grandmaster pulls it down."""
        return min(zone.dimmer, self.grandmaster)

    def set_grandmaster(self, value):
        with self.lock:
            self.grandmaster = max(0, min(100, int(value)))

    def set_zone_dimmer(self, zone, value):
        with self.lock:
            zone.dimmer = max(0, min(100, int(value)))

    # ── Zones ─────────────────────────────────────────────────────────────────

    def add_zone(self, name):
        name = name.strip()
        if not name:
            raise ValueError("Give the zone a name.")
        with self.lock:
            if any(z.name.lower() == name.lower() for z in self.zones):
                raise ValueError(f"There's already a zone called '{name}'.")
            zone = Zone(name)
            self.zones.append(zone)
            self.save()
            return zone

    def rename_zone(self, zone, name):
        name = name.strip()
        if not name:
            raise ValueError("Give the zone a name.")
        with self.lock:
            if any(z is not zone and z.name.lower() == name.lower() for z in self.zones):
                raise ValueError(f"There's already a zone called '{name}'.")
            zone.name = name
            self.save()

    def remove_zone(self, zone):
        with self.lock:
            self.zones.remove(zone)
            self.save()

    def zone_by_id(self, zone_id):
        return next((z for z in self.zones if z.id == zone_id), None)

    # ── Running looks ─────────────────────────────────────────────────────────

    def start_zone(self, zone, now, fade=0):
        with self.lock:
            self._start(zone, now, fade)

    def _start(self, zone, now, fade):
        zone._transition(make_renderer(zone.settings, now), fade, now)

    def stop_zone(self, zone, now, fade=0):
        with self.lock:
            zone._transition(None, fade, now)

    def start_all(self, now, fade=0):
        with self.lock:
            for z in self.zones:
                if not z.running:
                    self._start(z, now, fade)

    def stop_all(self, now, fade=0):
        with self.lock:
            for z in self.zones:
                if z.running or z.fading:
                    z._transition(None, fade, now)

    def apply_settings(self, zone, settings, now, fade=0):
        """Make `settings` the zone's look. If it's running, switch (cut or cross-fade)."""
        with self.lock:
            zone.settings = settings.copy()
            if zone.running:
                self._start(zone, now, fade)
            self.save()

    # ── Fixtures / addresses ──────────────────────────────────────────────────

    def all_fixtures(self):
        return [f for z in self.zones for f in z.fixtures]

    def zone_of(self, fixture):
        return next((z for z in self.zones if fixture in z.fixtures), None)

    def _overlaps(self, start, count, ignore=None):
        end = start + count - 1
        for f in self.all_fixtures():
            if f is not ignore and start <= f.end_address and f.start_address <= end:
                return f
        return None

    def _validate_address(self, start, fixture_type, ignore=None):
        if fixture_type not in FIXTURE_TYPES:
            raise ValueError(f"Unknown fixture type '{fixture_type}'.")
        count = channel_count(fixture_type)
        max_start = max_start_address(fixture_type)
        if not 1 <= start <= max_start:
            raise ValueError(f"Start address must be between 1 and {max_start} "
                             f"(this light uses {count} channels).")
        clash = self._overlaps(start, count, ignore)
        if clash:
            owner = self.zone_of(clash)
            where = f" in zone '{owner.name}'" if owner else ""
            raise ValueError(
                f"Channels {start}–{start + count - 1} overlap '{clash.name}'{where} "
                f"(ch {clash.start_address}–{clash.end_address}).")

    def next_start_address(self, fixture_type=DEFAULT_FIXTURE_TYPE):
        """Suggest an address: right after the highest fixture, else the first free gap."""
        with self.lock:
            count = channel_count(fixture_type)
            max_start = max_start_address(fixture_type)
            fixtures = self.all_fixtures()
            if not fixtures:
                return 1
            after_last = max(f.end_address for f in fixtures) + 1
            if after_last <= max_start and not self._overlaps(after_last, count):
                return after_last
            for start in range(1, max_start + 1):
                if not self._overlaps(start, count):
                    return start
            return None

    def add_fixture(self, zone, name, start_address, fixture_type):
        with self.lock:
            start = int(start_address)
            self._validate_address(start, fixture_type)
            fixture = Fixture(name, start, fixture_type)
            zone.fixtures.append(fixture)
            self.save()
            return fixture

    def add_fixtures(self, zone, names, start_address, step, fixture_type):
        """Add several fixtures at start, start + step, ... All-or-nothing."""
        if fixture_type not in FIXTURE_TYPES:
            raise ValueError(f"Unknown fixture type '{fixture_type}'.")
        if step < channel_count(fixture_type):
            raise ValueError(f"Address step must be at least {channel_count(fixture_type)} "
                             f"so the lights don't overlap.")
        with self.lock:
            added = []
            try:
                for i, name in enumerate(names):
                    start = int(start_address) + i * step
                    try:
                        self._validate_address(start, fixture_type)
                    except ValueError as e:
                        raise ValueError(f"'{name}' at address {start}: {e}") from None
                    fixture = Fixture(name, start, fixture_type)
                    zone.fixtures.append(fixture)
                    added.append(fixture)
            except ValueError:
                for f in added:
                    zone.fixtures.remove(f)
                raise
            self.save()
            return added

    def update_fixture(self, fixture, name, start_address, fixture_type):
        name = name.strip()
        if not name:
            raise ValueError("Give this light a name.")
        with self.lock:
            start = int(start_address)
            self._validate_address(start, fixture_type, ignore=fixture)
            fixture.name = name
            fixture.start_address = start
            fixture.fixture_type = fixture_type
            self.save()

    def remove_fixture(self, fixture):
        with self.lock:
            zone = self.zone_of(fixture)
            if zone:
                zone.fixtures.remove(fixture)
                self.save()

    def move_fixture(self, fixture, to_zone):
        with self.lock:
            zone = self.zone_of(fixture)
            if zone and zone is not to_zone:
                zone.fixtures.remove(fixture)
                to_zone.fixtures.append(fixture)
                self.save()

    # ── Output ────────────────────────────────────────────────────────────────

    def render_frame(self, now, dt):
        """Build the whole 512-channel frame. Channels no fixture uses stay at 0."""
        frame = bytearray(DMX_CHANNELS)
        with self.lock:
            for zone in self.zones:
                if not zone.running and not zone.fading:
                    # Fully stopped: leave every channel at 0, including 10-ch dimmers
                    zone.preview = [(0, 0, 0)] * len(zone.fixtures)
                    continue
                colors = zone.render(now, dt)
                brightness = self.zone_level(zone) / 100.0
                preview = []
                for fixture, color in zip(zone.fixtures, colors):
                    values = fixture.channel_values(color, brightness)
                    start = fixture.start_address - 1
                    frame[start:start + len(values)] = bytes(values)
                    preview.append(screen_color([v * brightness for v in color]))
                zone.preview = preview
        return frame

    # ── File ──────────────────────────────────────────────────────────────────

    def save(self):
        with self.lock:
            data = {'version': SHOW_FILE_VERSION, 'grandmaster': self.grandmaster,
                    'zones': [z.to_dict() for z in self.zones]}
        tmp = self.path + '.tmp'
        with open(tmp, 'w') as fp:
            json.dump(data, fp, indent=2)
        os.replace(tmp, self.path)  # never leave a half-written show file

    def _load(self):
        if not os.path.exists(self.path):
            return
        try:
            with open(self.path, 'r') as fp:
                data = json.load(fp)
        except Exception as e:
            self._set_aside(f"Couldn't read the show file ({e}).")
            return
        if 'zones' not in data:
            # Pre-zones file (plain fixture list): start fresh, as agreed for the zones update
            return
        try:
            self.grandmaster = max(0, min(100, int(data.get('grandmaster', 100))))
            self.zones = [Zone.from_dict(z) for z in data.get('zones', [])]
        except Exception as e:
            self.zones = []
            self.grandmaster = 100
            self._set_aside(f"Couldn't load the show file ({e}).")

    def _set_aside(self, reason):
        # Keep the unreadable file so saving the new empty show doesn't destroy it
        broken = self.path + '.broken'
        try:
            os.replace(self.path, broken)
            self.load_warning = (f"{reason}\n\nIt was saved as {os.path.basename(broken)}. "
                                 f"Starting empty.")
        except OSError:
            self.load_warning = f"{reason} Starting empty."
