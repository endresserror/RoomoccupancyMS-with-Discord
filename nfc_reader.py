from __future__ import annotations

import binascii
import time
from dataclasses import dataclass
from typing import Callable, Optional

import nfc


@dataclass(frozen=True)
class CardTouchEvent:
    idm_hex: str
    touched_at: float


def _extract_idm_hex(tag) -> Optional[str]:
    """Return FeliCa IDm as 16-hex uppercase string when available."""
    idm = getattr(tag, "idm", None)
    if not idm:
        return None
    if isinstance(idm, (bytes, bytearray)):
        return binascii.hexlify(idm).decode("ascii").upper()
    try:
        # Some tag implementations may expose IDm as hex string already
        return str(idm).upper()
    except Exception:
        return None


def run_reader_loop(
    on_touch: Callable[[CardTouchEvent], None],
    device: str = "usb",
    cooldown_seconds: float = 1.5,
    reconnect_delay_seconds: float = 2.0,
    stop_requested: Optional[Callable[[], bool]] = None,
) -> None:
    """Blocking loop: waits for card touches and calls on_touch.

    - device: usually 'usb' for RC-S380
    - cooldown_seconds: suppress repeated events from the same touch

    This function never returns unless interrupted.
    """

    last_seen_idm: Optional[str] = None
    last_seen_time: float = 0.0

    if stop_requested is None:
        stop_requested = lambda: False

    while True:
        if stop_requested():
            return
        try:
            with nfc.ContactlessFrontend(device) as clf:
                while True:
                    if stop_requested():
                        return
                    def _on_connect(tag):
                        nonlocal last_seen_idm, last_seen_time
                        idm_hex = _extract_idm_hex(tag)
                        now = time.time()
                        if idm_hex is None:
                            return True  # keep connected until removed

                        if (
                            last_seen_idm == idm_hex
                            and (now - last_seen_time) < cooldown_seconds
                        ):
                            return True

                        last_seen_idm = idm_hex
                        last_seen_time = now
                        on_touch(CardTouchEvent(idm_hex=idm_hex, touched_at=now))
                        return True

                    # rdwr keeps polling; on-connect runs when tag detected
                    clf.connect(rdwr={"on-connect": _on_connect, "terminate": stop_requested})

        except OSError:
            # Reader disconnected / permission issue / nfcpy couldn't open
            time.sleep(reconnect_delay_seconds)
        except KeyboardInterrupt:
            return
