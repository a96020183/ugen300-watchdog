# ugen300-watchdog

Keep an app answering when an ASUS UGen300 (Hailo-10H) hangs, gets unplugged or runs hot.

> Status: private, pre-release. Plumbing is tested with a stand-in chip. The real-device numbers below marked **pending** come from an overnight run on a UGen300 that has not happened yet.

## The problem

On HailoRT 5.3.2 / Windows we and other UGen300 users have seen:

- A generation that never returns. pyHailoRT holds the GIL while it generates, so the stuck call can freeze the rest of the process.
- Re-opening the device inside the same process can hang `release()`.
- Some USB-C ports only give 1.5 A. HailoRT then warns that the stick may run in reduced-performance mode.
- On a passive-cooled stick, long runs get hot.

If people are waiting on your app, for example someone is in the middle of a sentence, none of this may show.

## What it does

| | |
|---|---|
| **Child process** | Everything that touches the stick lives in one child process. The main process sends one call at a time. |
| **Kill and restart** | A call with no answer inside its budget kills the child. That call goes to your CPU spare. A new child starts in the background, and calls go back to the chip when it is up. |
| **Hedge** | If the chip has not answered within its usual slowest time, the CPU answers the same input now. The late chip answer is dropped. |
| **Heartbeat + heat** | Between calls, the chip temperature is read every 10 s. A child that died while idle is replaced before the next call. Above `hot_c` (or when HailoRT reports throttling), the methods you mark `offload` go to the CPU until the chip cools. |
| **Give up politely** | More than `max_restarts` failures in `restart_window_s` means the chip is left alone. The CPU keeps serving, and `health()` says so, so a person can re-plug it. |

Standard library only. The chip side uses whatever pyHailoRT API your models need.

## Use

```python
from ugen300_watchdog import ChipProcess, Supervisor, Watch

make = lambda: ChipProcess('my_app.chip:build', {'hef': 'models/x.hef'}, budgets={'transcribe': 8})
sup = Supervisor(make(), make_spare=MyCpuModels, remake=make, hedge_s={'transcribe': 3.0}, offload={'detect'})
watch = Watch(sup)                      # every 10 s, only when idle
text = sup.call('transcribe', audio)    # chip, or the CPU while the chip recovers
print(sup.health(), watch.summary())
```

`my_app.chip:build` runs **inside the child**. It returns an object whose methods you call by name, plus an optional `release()`. A fuller example is in `examples/speech_and_llm.py`.

## Measured on a real UGen300

Setup: ASUS UX310UQ notebook, Windows 10, HailoRT 5.3.2, USB-C at 1.5 A. Whisper-Small + Qwen2.5-1.5B + YOLOX-Tiny on one VDevice.

| | Result |
|---|---|
| Kill the child in the middle of an LLM generation, then reopen | 10/10 usable without re-plugging; next open +2.5 s |
| `os._exit` without release, then reopen | 10/10 usable; next open +2.5 s |
| Normal release, then reopen | 10/10 usable; release ~2.9 s |
| 3 models, 100 rounds, one call at a time | 0 errors, 0 disconnects (Kernel-PnP 1010: 0) |
| Recovery time after a kill / after a simulated unplug | **pending** |
| Overnight run: disconnects, temperature curve, throttling | **pending** |

## Tests

```
python -m unittest discover -s tests
```

These use a stand-in chip, so no UGen300 is needed. They cover a hang, a crash, errors keeping their type, a failed start, CPU then back to the chip, hedging, giving up, the heartbeat finding a dead child, and the heat offload.

## License

To be decided before release.
