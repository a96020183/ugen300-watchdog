# ugen300-watchdog

Keep an app answering when an ASUS UGen300 (Hailo-10H) hangs, gets unplugged or runs hot.

> Status: alpha (0.3.0). Plumbing is tested with a stand-in chip. The real-device numbers below were measured on a UGen300 (2026-11-29 to 12-01) with the same design inside [RobinSave](https://github.com/a96020183/RobinSave)'s station ([`backends/chip_process.py`](https://github.com/a96020183/RobinSave/blob/main/backends/chip_process.py) there), not with this package's own code.

This repository has two tools:

- **`hailo-doctor`** checks a Hailo-8, Hailo-10H or UGen300 with one command and writes a report that you can post when you ask for help.
- **`ugen300_watchdog`** keeps your app answering from the CPU while the chip hangs.

This started with a real failure. We were building RobinSave for an ASUS UGen300 competition in 2026, and the stick sometimes hung in the middle of a sentence. We built the watchdog first, then the checks we wished we had. This is an unofficial community project, not affiliated with ASUS or Hailo.

## hailo-doctor

People who ask for help with a Hailo chip are often asked for the same things first: the exact command, the whole error, the model file, the versions. This collects them in one go.

```
pip install git+https://github.com/a96020183/ugen300-watchdog

hailo-doctor                                  # check the device, driver, versions and firmware
hailo-doctor --run python app.py --hef m.hef  # run your command, then write hailo-report.md
hailo-doctor --report report.md               # the report without running anything
hailo-doctor --text error.txt                 # explain output that somebody pasted
```

`--run` shows your program as usual. When it ends, or when you press Ctrl+C, the report holds:

- the command, how it ended, and its output (the first 60 and last 200 lines)
- the new lines in HailoRT's own log file
- which chip the `.hef` file was built for
- the system, the driver and library versions, the firmware, the PCIe link and the kernel log

What to know:

- The checks only read. Commands that would change your system are printed and marked, never run. With `--run`, your own command does whatever it always does.
- Names, addresses, serial numbers and passwords are removed from the report as far as they are recognised. Read it before you post it. Nothing is sent anywhere.
- It names a cause when a message or a version number points to one, with a link to where that was seen. Otherwise it says that it does not know. It can be wrong: please open an issue with the report.
- It does not cover compiling models.
- Standard library only, Python 3.9 or newer.
- Tested on Windows and Linux without a chip. A check on real hardware is still open.

`--json` is for scripts. For Claude Code, Codex and similar assistants there is a skill in [`skills/hailo-doctor`](skills/hailo-doctor/SKILL.md).

# The watchdog

## The problem

On HailoRT 5.3.2 / Windows we have seen:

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
| **Heartbeat + heat** | The chip temperature is read every 10 s (in RobinSave also during calls: the control channel answers in about 1 ms). A child that died while idle is replaced before the next call. Above `hot_c` (or when HailoRT reports throttling), the methods you mark `offload` go to the CPU until the chip cools. |
| **Say when a restart is not enough** | After `wedged_after` failed restarts in a row, or when the child cannot be killed, `health()['wedged']` turns true and `on_wedged(health)` is called once. The CPU keeps serving. Use the hook to alert a person or schedule a reboot. |
| **Give up politely** | More than `max_restarts` failures in `restart_window_s` means the chip is left alone. The CPU keeps serving, and `health()` says so, so a person can re-plug it. |

Standard library only. The chip side uses whatever pyHailoRT API your models need.

## Install

```
pip install git+https://github.com/a96020183/ugen300-watchdog
```

Python 3.9 or newer, no other packages. pyHailoRT (`hailo_platform`) comes from Hailo and is only needed by your own chip code. 
### What has been tested where

| | Stand-in chip | Real chip |
|---|---|---|
| Windows + ASUS UGen300 (USB) | yes | the same design inside RobinSave, not yet this package |
| Linux x86-64 and arm64 | yes, in CI | not yet |
| Raspberry Pi 5 + AI HAT+ 2 (Hailo-10H, PCIe) | not yet | not yet, reports welcome |

To check your own device, clone the repo and run `python tools/real_device_check.py --hef your_model.hef`. It makes 200 calls, kills the child 5 times and writes a JSON report. Reports in an issue are welcome, failures too.

### Raspberry Pi AI HAT+ 2: what to expect

Killing the child frees your app. It does not repair the chip. Hailo-10H users on the Pi have reported states that outlive the process, such as [the connection closing after about 5,000 frames](https://community.hailo.ai/t/hailo-10h-communication-closed-after-5000-frames-of-continuous-inference-ai-hat-2-pi-5/19012) and [throughput dropping until a host reboot](https://community.hailo.ai/t/hailo-10h-throughput-degrades-irreversibly-within-minutes-of-continuous-use-125-41-fps-only-host-reboot-recovers/19218). For the first kind, this package is meant to keep your app answering from the CPU and tell you a reboot is needed. It does not detect a slow drop in throughput; `hedge_s` only covers single calls that run late.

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
| Child killed mid-generation (Whisper-Small + Qwen + YOLOX in the child), 5 times | 0 calls lost: the CPU spare answered in 1.7–2.5 s; back on the chip in 72 s (reloading three models) |
| Child killed mid-call (speech + camera only, no LLM), 3 times | 0 calls lost (CPU answered in 1.5–1.9 s); back on the chip in 6.9–7.2 s |
| Stick physically pulled and plugged back, 5 times | 0 calls lost; back on the chip 9–50 s after Windows saw the stick again (the long ones were back-off; the station now looks for the stick every 2 s) |
| Overnight, 12.7 h, 2,961 rounds (speech + camera on the chip) | 0 disconnects, 0 errors, 0 restarts; chip max 41.4 °C, mean 37.4 °C (4,416 readings) |
| Throttling state | not readable on firmware 5.3.2 (`HAILO_UNSUPPORTED_FW_VERSION`), so heat is judged by temperature only |

## Tests

```
python -m unittest discover -s tests
```

These use a stand-in chip, so no UGen300 is needed. They cover a hang, a crash, errors keeping their type, a failed start, CPU then back to the chip, hedging, giving up, a chip that needs a person, the heartbeat finding a dead child, and the heat offload.

## License

Apache-2.0, see [LICENSE](LICENSE).

## Lessons from the real device

- Do not fake an unplug with `pnputil /disable-device` while HailoRT holds the stick: Windows queues the disable for the next boot and the stick keeps working, then comes back disabled after the next replug or reboot.
- Keep the physical device object alive when you read the temperature: `vdevice.get_physical_devices()[0].control` on one line releases the device and every later read fails.
- Kernel-PnP event 1010 did not appear on a real unplug, so the app's own errors (`HAILO_LIBUSB_FAILURE`, `HAILO_OUT_OF_PHYSICAL_DEVICES`) are the signal to watch.
- Swapping one LLM HEF for another inside the same process broke the device (`HAILO_TIMEOUT`, then `HAILO_INVALID_OPERATION`). Start a new child to change models.
