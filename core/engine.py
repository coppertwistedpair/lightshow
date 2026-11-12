import threading
import time
import traceback


class Engine:
    """Renders every zone ~40 times a second and hands the frame to the DMX output.

    Runs whether or not the interface is connected, so the on-screen previews
    work without hardware.
    """

    FRAME_TIME = 0.025

    def __init__(self, show, dmx):
        self.show = show
        self.dmx = dmx
        self._running = False
        self._thread = None
        self.last_error = None

    def start(self):
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=1)
        self._thread = None

    def tick(self, now, dt):
        self.dmx.set_frame(self.show.render_frame(now, dt))

    def _loop(self):
        last = time.monotonic()
        while self._running:
            now = time.monotonic()
            try:
                self.tick(now, now - last)
                self.last_error = None
            except Exception:
                # Keep the show running; one bad frame must not kill the lights
                self.last_error = traceback.format_exc()
            last = now
            time.sleep(max(0.0, self.FRAME_TIME - (time.monotonic() - now)))
