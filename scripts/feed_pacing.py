"""Coordinate request starts across collector threads, preserving server cooldowns."""
import os
import threading
import time
from email.utils import parsedate_to_datetime

_lock = threading.Lock()
_next = 0.
_floor = float(os.getenv('PBP_INTERVAL','0'))
_gap = _floor


def before():
    global _next
    if not _floor:
        return
    while True:
        with _lock:
            delay = _next-time.monotonic()
            if delay <= 0:
                _next = time.monotonic()+_gap
                return
        time.sleep(delay)


def after(code, headers):
    global _next, _gap
    if not _floor:
        return
    with _lock:
        if code in (429,503):
            from refresh_stats import count
            count(f'PBPStats HTTP {code} pauses')
            value = headers.get('Retry-After') if headers else None
            try:
                delay = float(value)
            except (ValueError,TypeError):
                try:
                    delay = parsedate_to_datetime(value).timestamp()-time.time()
                except (ValueError,TypeError,AttributeError):
                    delay = 0
            _gap = min(20.,_gap*1.6)
            wait = max(15.,delay,_gap*2)
            _next = max(_next,time.monotonic()+wait)
            print(f'PBPStats {code}, pausing {wait:.1f}s, interval {_gap:.1f}s',flush=True)
        elif code == 200:
            _gap = max(_floor,_gap*.93)
