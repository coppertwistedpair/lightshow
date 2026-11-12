"""Looks a zone can run. A renderer turns time into one color per fixture.

Renderers never touch DMX: the engine calls render() every frame, then applies
brightness, transitions and channel mapping. Each renderer is built from a
frozen ZoneSettings, so changing a look means building a new renderer (which
is what lets the engine cross-fade old -> new).
"""
import colorsys
import math
import random
from dataclasses import dataclass, field

BLACK = (0, 0, 0, 0, 0, 0)

# key -> (label, uses_colors, uses_timing, uses_speed)
MODES = {
    'cycle':     ('Color Cycle', True,  True,  False),
    'rainbow':   ('Rainbow',     False, False, True),
    'strobe':    ('Strobe',      True,  False, True),
    'candle':    ('Candle',      False, False, False),
    'police':    ('Police',      False, False, True),
    'fireworks': ('Fireworks',   False, False, False),
}


@dataclass
class ZoneSettings:
    mode: str = 'cycle'
    colors: list = field(default_factory=lambda: [(255, 0, 0, 0, 0, 0), (0, 0, 255, 0, 0, 0)])
    fade: float = 3.0
    hold: float = 0.0
    chase: bool = False
    speed: int = 8  # 1..20, used by rainbow / strobe / police

    def copy(self):
        return ZoneSettings(self.mode, [tuple(c) for c in self.colors],
                            self.fade, self.hold, self.chase, self.speed)

    def to_dict(self):
        return {'mode': self.mode, 'colors': [list(c) for c in self.colors],
                'fade': self.fade, 'hold': self.hold, 'chase': self.chase, 'speed': self.speed}

    @staticmethod
    def from_dict(d):
        s = ZoneSettings()
        s.mode = d.get('mode', s.mode) if d.get('mode') in MODES else s.mode
        colors = [tuple(int(v) for v in c) for c in d.get('colors', [])]
        s.colors = colors or s.colors
        s.fade = float(d.get('fade', s.fade))
        s.hold = float(d.get('hold', s.hold))
        s.chase = bool(d.get('chase', s.chase))
        s.speed = int(d.get('speed', s.speed))
        return s

    def __eq__(self, other):
        return isinstance(other, ZoneSettings) and self.to_dict() == other.to_dict()


def make_renderer(settings, now):
    cls = {
        'cycle': CycleRenderer, 'rainbow': RainbowRenderer, 'strobe': StrobeRenderer,
        'candle': CandleRenderer, 'police': PoliceRenderer, 'fireworks': FireworksRenderer,
    }[settings.mode]
    return cls(settings.copy(), now)


def _sync_states(states, count, make_state):
    """Grow/shrink per-fixture state when fixtures are added or removed while running."""
    while len(states) < count:
        states.append(make_state())
    del states[count:]


class _Renderer:
    def __init__(self, settings, now):
        self.settings = settings
        self.start = now

    def render(self, now, dt, n):
        raise NotImplementedError


class CycleRenderer(_Renderer):
    """Fade through the color list. Chase: each fixture is offset one color slot."""

    def __init__(self, settings, now):
        super().__init__(settings, now)
        colors = settings.colors
        self.colors = list(colors) if len(colors) >= 2 else list(colors) + [BLACK]

    def _color_at(self, pos):
        colors, n = self.colors, len(self.colors)
        fade, hold = self.settings.fade, self.settings.hold
        step_time = max(fade + hold, 0.01)
        pos %= n
        idx = int(pos) % n
        t_in_step = (pos - int(pos)) * step_time
        if t_in_step < hold or fade <= 0:
            return colors[idx]
        t = max(0.0, min(1.0, (t_in_step - hold) / fade))
        t = (1 - math.cos(t * math.pi)) / 2  # ease in/out
        a, b = colors[idx], colors[(idx + 1) % n]
        return tuple(x + (y - x) * t for x, y in zip(a, b))

    def render(self, now, dt, n):
        step_time = max(self.settings.fade + self.settings.hold, 0.01)
        pos = (now - self.start) / step_time
        if self.settings.chase:
            return [self._color_at(pos + i) for i in range(n)]
        return [self._color_at(pos)] * n


class RainbowRenderer(_Renderer):
    """HSV sweep; fixtures are spread around the hue wheel."""

    def render(self, now, dt, n):
        cycle_seconds = max(0.3, 21 - self.settings.speed)  # speed 1 -> 20 s, 20 -> 1 s
        base = ((now - self.start) / cycle_seconds) % 1.0
        out = []
        for i in range(n):
            r, g, b = colorsys.hsv_to_rgb((base + i / max(n, 1)) % 1.0, 1.0, 1.0)
            out.append((r * 255, g * 255, b * 255, 0, 0, 0))
        return out


class StrobeRenderer(_Renderer):
    """Sparkle strobe: each fixture flashes the first color at random times."""

    def __init__(self, settings, now):
        super().__init__(settings, now)
        self.color = settings.colors[0] if settings.colors else (255, 255, 255, 0, 0, 0)
        self.states = []

    def render(self, now, dt, n):
        rate = max(0.5, min(30.0, float(self.settings.speed)))
        _sync_states(self.states, n, lambda: {'lit': False, 'next': now + random.uniform(0, 1.0)})
        out = []
        for s in self.states:
            if now >= s['next']:
                s['lit'] = not s['lit']
                # Flash lasts at least ~2 DMX frames so it actually gets sent
                s['next'] = now + (random.uniform(0.05, 0.08) if s['lit']
                                   else random.uniform(0.1, 1.2) / rate)
            out.append(self.color if s['lit'] else BLACK)
        return out


class CandleRenderer(_Renderer):
    """Warm flame flicker, independent per fixture."""

    def __init__(self, settings, now):
        super().__init__(settings, now)
        self.states = []

    def render(self, now, dt, n):
        dt = min(dt, 0.05)
        _sync_states(self.states, n, lambda: {
            'bri': 1.0, 'target': random.uniform(0.7, 1.0),
            'speed': random.uniform(3.0, 9.0), 'amber_bias': random.uniform(0.6, 1.0)})
        out = []
        for s in self.states:
            s['bri'] += (s['target'] - s['bri']) * s['speed'] * dt
            if abs(s['target'] - s['bri']) < 0.02:
                s['target'] = random.uniform(0.40, 1.0)
                s['speed'] = random.uniform(2.0, 14.0)
                s['amber_bias'] = random.uniform(0.5, 1.0)
            bri = max(0.0, min(1.0, s['bri']))
            out.append((255 * bri, 30 * bri * bri, 3 * bri, 220 * bri * s['amber_bias'], 0, 0))
        return out


class PoliceRenderer(_Renderer):
    """All fixtures: three red bursts, pause, three blue bursts, pause."""

    RED = (255, 0, 0, 0, 0, 0)
    BLUE = (0, 0, 255, 0, 0, 0)

    def render(self, now, dt, n):
        rate = max(1.0, min(20.0, self.settings.speed * 0.75))
        beat = 1.0 / rate
        on, off, pause = beat * 0.30, beat * 0.15, beat * 0.30
        half = 3 * (on + off) + pause
        t = (now - self.start) % (2 * half)
        color = self.RED if t < half else self.BLUE
        t %= half
        lit = t < 3 * (on + off) and (t % (on + off)) < on
        return [color if lit else BLACK] * n


class FireworksRenderer(_Renderer):
    """Random color pops that decay to black, unsynced per fixture."""

    COLORS = [
        (255, 0, 0, 0, 0, 0), (255, 100, 0, 0, 0, 0), (255, 200, 0, 0, 0, 0),
        (255, 255, 0, 0, 0, 0), (0, 255, 80, 0, 0, 0), (0, 100, 255, 0, 0, 0),
        (140, 0, 255, 0, 0, 0), (255, 0, 180, 0, 0, 0), (0, 220, 255, 0, 0, 0),
        (255, 255, 255, 0, 0, 0),
    ]

    def __init__(self, settings, now):
        super().__init__(settings, now)
        self.states = []

    def render(self, now, dt, n):
        dt = min(dt, 0.05)
        _sync_states(self.states, n, lambda: {
            'c': [0.0] * 6, 'half_life': 1.5, 'next_fire': now + random.uniform(0.0, 2.5)})
        out = []
        for s in self.states:
            if now >= s['next_fire'] and max(s['c'][:3]) < 8:
                s['c'] = [float(v) for v in random.choice(self.COLORS)]
                s['half_life'] = random.uniform(0.6, 2.0)
                s['next_fire'] = float('inf')  # re-armed once dark
            decay = 0.5 ** (dt / s['half_life'])
            s['c'] = [v * decay for v in s['c']]
            if max(s['c'][:3]) < 4 and s['next_fire'] == float('inf'):
                s['next_fire'] = now + random.uniform(0.3, 3.0)
            out.append(tuple(s['c']))
        return out


# (name, settings) applied to a zone as pending changes
HOLIDAY_PRESETS = [
    ('Christmas',     ZoneSettings('cycle', [(255,0,0,0,0,0), (0,200,0,0,0,0), (255,255,255,0,0,0)], 2, 2)),
    ('Halloween',     ZoneSettings('cycle', [(130,0,180,0,0,0), (255,80,0,0,0,0), (0,200,20,0,0,0)], 3, 2)),
    ('July 4th',      ZoneSettings('cycle', [(255,0,0,0,0,0), (255,255,255,0,0,0), (0,0,220,0,0,0)], 1, 2)),
    ("Valentine's",   ZoneSettings('cycle', [(255,20,80,0,0,0), (200,0,40,0,0,0), (255,160,180,0,0,0), (255,255,255,0,0,0)], 3, 2)),
    ("St. Patrick's", ZoneSettings('cycle', [(0,200,0,0,0,0), (210,200,0,0,0,0)], 2, 1)),
    ('Hanukkah',      ZoneSettings('cycle', [(255,255,255,0,0,0), (0,80,220,0,0,0)], 2, 3)),
    ('New Year',      ZoneSettings('fireworks')),
    ('Mardi Gras',    ZoneSettings('cycle', [(0,180,0,0,0,0), (160,0,200,0,0,0), (220,190,0,0,0,0)], 2, 1)),
]
