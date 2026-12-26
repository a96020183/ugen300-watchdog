"""A stand-in chip object for the tests. Special inputs: HANG, SLOW, CRASH, BUSY, BOOM."""
import os
import time


class FakeChip:
    def __init__(self, fail=False):
        if fail:
            raise RuntimeError('no UGen300 found')

    def info(self):
        return {'model': 'fake'}

    def run(self, x):
        if x == 'HANG':
            time.sleep(120)
        if x == 'SLOW':
            time.sleep(1.5)
        if x == 'CRASH':
            os._exit(3)
        if x == 'BUSY':
            raise TimeoutError('HAILO_TIMEOUT')
        if x == 'BOOM':
            raise ValueError('bad input')
        return {'by': os.getpid()}

    def thermal(self):
        path = os.environ.get('FAKE_CHIP_TEMP_FILE')
        return {'max_c': float(open(path).read()) if path and os.path.exists(path) else 41.5}

    def echo(self, x, wait_s=0):
        time.sleep(wait_s)
        return x if isinstance(x, (int, str)) else len(x)

    def release(self):
        time.sleep(float(os.environ.get('FAKE_CHIP_RELEASE_S', 0)))


def build(**kw):
    return FakeChip(**kw)


def dies(**kw):
    os._exit(7)
