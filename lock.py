"""Lets only one run touch the papers at a time, whether it was started by the schedule or by hand."""
import os, sys, time
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def only_one(wait=120):
    with open(Path(__file__).with_name("run.lock"), "a+") as f:
        stop = time.monotonic() + wait
        while True:
            try:
                f.seek(0)
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() > stop:
                    sys.exit("Another run is still in progress.")
                time.sleep(1)
        try:
            yield
        finally:
            if os.name == "nt":
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
