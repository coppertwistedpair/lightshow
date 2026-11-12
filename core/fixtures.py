# Colors throughout the app are 6-tuples in this order:
COLOR_FIELDS = ('r', 'g', 'b', 'a', 'w', 'uv')  # red, green, blue, amber, white, UV/purple

# Supported lights. 'channels' lists what goes on Ch1, Ch2, ... for that model:
#   a color field name  -> that color value (scaled by brightness unless the model has 'dim')
#   'dim'               -> the fixture's own master dimmer, driven by zone/grandmaster brightness
#   a number            -> sent unchanged (strobe off, built-in programs off, ...)
FIXTURE_TYPES = {
    'rockwedge': {
        'label': 'Rockville Rockwedge (6-ch)',
        # From the Rockville manual: R, G, B, White, Amber, Purple.
        # (The GDTF profile in profiles/ swaps White/Amber; the manual is correct.)
        'channels': ('r', 'g', 'b', 'w', 'a', 'uv'),
    },
    'bestpar50': {
        'label': 'Rockville BestPar 50 (6-ch)',
        'channels': ('r', 'g', 'b', 'w', 'a', 'uv'),  # manual: R, G, B, White, Amber, Purple
    },
    'bestpar50_10ch': {
        'label': 'Rockville BestPar 50 (10-ch)',
        # manual: Dimmer, R, G, B, White, Amber, Purple, Strobe, Function, Function speed.
        # Strobe off; function 0 = "Close" (no built-in program).
        'channels': ('dim', 'r', 'g', 'b', 'w', 'a', 'uv', 0, 0, 0),
    },
}
DEFAULT_FIXTURE_TYPE = 'rockwedge'
DMX_CHANNELS = 512


def channel_count(fixture_type):
    return len(FIXTURE_TYPES[fixture_type]['channels'])


def max_start_address(fixture_type):
    """Last start address where a fixture of this type still fits in the universe."""
    return DMX_CHANNELS - channel_count(fixture_type) + 1


class Fixture:
    """One DMX address block. Several physical lights may share it (same address = same output)."""

    def __init__(self, name, start_address, fixture_type=DEFAULT_FIXTURE_TYPE):
        if fixture_type not in FIXTURE_TYPES:
            raise ValueError(f"Unknown fixture type '{fixture_type}'.")
        self.name = name
        self.start_address = start_address
        self.fixture_type = fixture_type

    @property
    def type_label(self):
        return FIXTURE_TYPES[self.fixture_type]['label']

    @property
    def channel_count(self):
        return channel_count(self.fixture_type)

    @property
    def end_address(self):
        return self.start_address + self.channel_count - 1

    def channel_values(self, color, brightness=1.0):
        """DMX values for a (r, g, b, a, w, uv) color at brightness 0..1.

        Models with a 'dim' channel dim through it (smoother at low levels);
        others get their color channels scaled.
        """
        layout = FIXTURE_TYPES[self.fixture_type]['channels']
        color_scale = 1.0 if 'dim' in layout else brightness
        by_field = {f: (color[i] if i < len(color) else 0) for i, f in enumerate(COLOR_FIELDS)}
        values = []
        for c in layout:
            if c == 'dim':
                values.append(round(255 * brightness))
            elif isinstance(c, str):
                values.append(round(by_field[c] * color_scale))
            else:
                values.append(c)
        return [max(0, min(255, int(v))) for v in values]

    def to_dict(self):
        return {'name': self.name, 'start_address': self.start_address, 'type': self.fixture_type}

    @staticmethod
    def from_dict(d):
        return Fixture(d['name'], d['start_address'], d.get('type', DEFAULT_FIXTURE_TYPE))
