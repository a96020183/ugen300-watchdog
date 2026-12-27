"""ugen300-watchdog: keep an app answering when an ASUS UGen300 (Hailo-10H) hangs, is unplugged or runs hot.

    from ugen300_watchdog import ChipProcess, Supervisor, Watch

    def open_chip():
        return ChipProcess('my_app.chip:build', {'hef_dir': 'models'})      # build() runs in a child process

    if __name__ == '__main__':                                              # the child process imports this file again
        sup = Supervisor(open_chip(), make_spare=MyCpuModels, remake=open_chip,
                         hedge_s={'transcribe': 3.0})                       # CPU answers if the chip is slow
        watch = Watch(sup)                                                  # temperature + heartbeat every 10 s
        text = sup.call('transcribe', audio)                                # chip, or CPU while it recovers

What it does
* Every model that uses the stick lives in one child process. The main process sends one call at a time
  (one-at-a-time is the most stable pattern we measured on the UGen300).
* A call with no answer inside its budget kills the child. That call, and every call until the chip is back,
  goes to your CPU spare. A new child starts in the background; when it is up, calls go back to the chip.
* hedge_s: if the chip has not answered within its usual slowest time, the CPU answers the same input now.
* Watch: between calls, read the chip temperature every 10 s. A child that died while idle is replaced before
  the next call. Above hot_c the optional `offload` methods go to the CPU until it cools.
* A chip that fails more than max_restarts times in restart_window_s is left alone; the CPU keeps serving and
  health() says so, so a person can re-plug it.

Measured on a real UGen300 with the same design inside RobinSave (HailoRT 5.3.2, Windows 10): killing the child in the middle of an LLM generation left
the stick usable 10/10 times without re-plugging; the next open took about 2.5 s longer. See README for numbers.
"""
from .core import (CannotSend, ChipBusy, ChipCallError, ChipGone, ChipHung, ChipProcess, Supervisor, SupervisorSwitching,
                   Watch, is_timeout, read_thermal)

__all__ = ['ChipProcess', 'Supervisor', 'Watch', 'read_thermal', 'is_timeout',
           'ChipHung', 'ChipGone', 'ChipBusy', 'ChipCallError', 'CannotSend', 'SupervisorSwitching']
__version__ = '0.3.0'
