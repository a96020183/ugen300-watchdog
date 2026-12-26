# ugen300-watchdog

[![tests](https://github.com/a96020183/ugen300-watchdog/actions/workflows/tests.yml/badge.svg)](https://github.com/a96020183/ugen300-watchdog/actions/workflows/tests.yml)
[![licence](https://img.shields.io/badge/licence-Apache--2.0-blue)](https://github.com/a96020183/ugen300-watchdog/blob/main/LICENSE)

Two small tools for people who run AI models on a Hailo chip (Hailo-8, Hailo-10H, ASUS UGen300, Raspberry Pi AI HAT+):

- **`hailo-doctor`** looks at the device, the driver, the versions and the error message, and says what does not fit together. It also writes one report that you can post when you ask for help.
- **`ugen300_watchdog`** keeps your app answering from the CPU while the chip hangs, is unplugged or runs hot.

```
$ hailo-doctor --text error.txt
Found: driver 4.20.0, HailoRT 4.21.0

Most likely cause: The PCIe driver (4.20.0) and the HailoRT library (4.21.0) are different versions
  HailoRT refuses to talk to a driver of another version.
  Seen in:
     [HailoRT] [error] CHECK failed - Driver version (4.20.0) is different from library version (4.21.0)
  What to do:
     $ modinfo hailo_pci hailo1x_pci 2>/dev/null | grep -E "^(filename|version)"
     ...
     $ sudo reboot      <- changes the system
  Source: https://community.hailo.ai/t/18373 ...
```

Standard library only, Python 3.9 or newer, Apache-2.0. Status: alpha. What has and has not been tested on real hardware is in [the table below](#what-has-been-tested-where).

This started with a real failure. We were building RobinSave for an ASUS UGen300 competition in 2026, and the stick sometimes hung in the middle of a sentence. We built the watchdog first, then the checks we wished we had.

This is an unofficial community project. It is not affiliated with Hailo, Microchip, ASUS or Raspberry Pi. Product names belong to their owners and are used here only to say what the tools work with.

## hailo-doctor

It is meant for the moment before you ask for help. If a known cause fits, you get it with the steps and the link. If not, you have one report with what a helper needs. In 118 of 383 older threads about something broken on Hailo's forum, a helper had to ask for more information first: the full error, the model file, the system, the command. (Threads labelled with an AI model, each request checked against its quote.)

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
- It names a cause only when a message or a version number points to one, with a link to where that was seen. Otherwise it says that it does not know. It can be wrong: please open an issue with the report.
- It does not cover compiling models.
- Standard library only, Python 3.9 or newer.
- Tested on Windows and Linux without a chip. A check on real hardware is still open.

Other tools that may fit you better: [hailo_installer](https://github.com/giladnah/hailo_installer) also checks and repairs a Linux setup, the doctor in [hailo-rpi5-custom-yolo](https://github.com/baig1102/hailo-rpi5-custom-yolo) is made for the Pi 5 with a Hailo-8L, and Hailo's own [check_installed_packages.sh](https://github.com/hailo-ai/hailo-apps/blob/main/scripts/check_installed_packages.sh) compares versions on Linux. This one adds Windows and the UGen300, error text that somebody pasted, and a report without private details.

`--json` is for scripts. For Claude Code, Codex and similar assistants there is a skill in [`skills/hailo-doctor`](https://github.com/a96020183/ugen300-watchdog/blob/main/skills/hailo-doctor/SKILL.md).

## The watchdog

### The problem

On HailoRT 5.3.2 / Windows we have seen:

- A generation that gave no answer within our limit of 8 to 10 seconds, where 3 are normal. pyHailoRT holds the GIL while it generates, so the stuck call also freezes the other threads of the process.
- `release()` hanging when the device is re-opened inside the same process.
- Some USB-C ports only give 1.5 A. HailoRT then warns that the stick may run in reduced-performance mode.
- On a passive-cooled stick, long runs get hot.

If people are waiting on your app, for example someone is in the middle of a sentence, none of this may show.

**Update HailoRT first.** 5.5.0 came out on 2026-10-28, and [one user](https://community.hailo.ai/t/19950) reports that stalls every few hours were gone after moving from 5.1.1 to 5.4.0. We have not repeated our own measurements on 5.5.0. Going by the source code, a generation still holds the GIL in 5.5.0, while `VDevice.release()` no longer does.

### What it does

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

Raspberry Pi OS and other new Linux systems refuse `pip install` outside a virtual environment. Use `pipx install git+https://github.com/a96020183/ugen300-watchdog` for the `hailo-doctor` command. For the watchdog, install into the environment of your app; make it with `python3 -m venv --system-site-packages`, or it will not see the Hailo packages from apt.

Python 3.9 or newer, no other packages. pyHailoRT (`hailo_platform`) comes from Hailo and is only needed by your own chip code.

### What has been tested where

| | Stand-in chip | Real chip |
|---|---|---|
| Windows + ASUS UGen300 (USB) | yes | the same design inside RobinSave, not yet this package |
| Linux x86-64 and arm64 | yes, in CI | not yet |
| Raspberry Pi 5 + AI HAT+ 2 (Hailo-10H, PCIe) | not yet | not yet, reports welcome |

To check your own device, clone the repo and run `python tools/real_device_check.py --hef your_model.hef`. It makes 200 calls, kills the child 5 times and writes a JSON report. Reports in an issue are welcome, failures too.

### Raspberry Pi AI HAT+ 2: what to expect

Killing the child frees your app. It does not repair the chip. Hailo-10H users on the Pi have reported states that outlive the process:

- [The connection closes after about 5,000 frames](https://community.hailo.ai/t/19012) on HailoRT 5.1.1, and only cutting the power helped. 5.2.0 fixed it for inference alone, but not together with a USB camera. For this kind, the package is meant to keep your app answering from the CPU and to tell you that a person has to cut the power.
- [Throughput drops until a reboot](https://community.hailo.ai/t/19218) on 5.3.0. The same user did not see it on 5.1.1, and Hailo could not reproduce it. The package does not detect a slow drop; `hedge_s` only covers single calls that run late.

## Use

```python
from ugen300_watchdog import ChipProcess, Supervisor, Watch

def open_chip():
    return ChipProcess('my_app.chip:build', {'hef': 'models/x.hef'}, budgets={'transcribe': 8})

if __name__ == '__main__':                  # needed: the child process imports this file again
    sup = Supervisor(open_chip(), make_spare=MyCpuModels, remake=open_chip,
                     hedge_s={'transcribe': 3.0}, offload={'detect'})
    watch = Watch(sup)                      # every 10 s, only when idle
    text = sup.call('transcribe', audio)    # chip, or the CPU while the chip recovers
    print(sup.health(), watch.summary())
    sup.release()
```

With `Supervisor(None, ...)` instead of `open_chip()` the app starts on the CPU and opens the chip in the background, so it also starts when the stick is not plugged in.

`my_app.chip:build` runs **inside the child**. It returns an object whose methods you call by name, plus an optional `release()`. A fuller example is in [`examples/speech_and_llm.py`](https://github.com/a96020183/ugen300-watchdog/blob/main/examples/speech_and_llm.py).

## Measured on a real UGen300

These numbers were measured from 2026-11-29 to 12-01 with the same design inside [RobinSave](https://github.com/a96020183/RobinSave) ([`backends/chip_process.py`](https://github.com/a96020183/RobinSave/blob/main/backends/chip_process.py)), not with this package's own code.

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
| Throttling state | not readable on firmware 5.3.2 (`HAILO_UNSUPPORTED_FW_VERSION`), so heat is judged by temperature only. The author of [ugentop](https://github.com/realzombiegeek/ugentop) reports the same for 5.5.0 |

## Tests and contributing

```
python -m unittest discover -s tests
```

These use a stand-in chip, so no UGen300 is needed. They cover hangs, crashes, failed starts, a process that cannot be killed, the way to the CPU and back, the heartbeat and the heat offload, and for hailo-doctor the rules, healthy devices that must stay healthy, and 121 texts with private details.

Reports from hardware that I do not have are the most useful contribution, see [CONTRIBUTING.md](https://github.com/a96020183/ugen300-watchdog/blob/main/CONTRIBUTING.md). Changes per version are in [CHANGELOG.md](https://github.com/a96020183/ugen300-watchdog/blob/main/CHANGELOG.md).

## Lessons from the real device

- Do not fake an unplug with `pnputil /disable-device` while HailoRT holds the stick: Windows queues the disable for the next boot and the stick keeps working, then comes back disabled after the next replug or reboot.
- Keep the physical device object alive when you read the temperature: `vdevice.get_physical_devices()[0].control` on one line releases the device and every later read fails.
- Kernel-PnP event 1010 did not appear on a real unplug, so the app's own errors (`HAILO_LIBUSB_FAILURE`, `HAILO_OUT_OF_PHYSICAL_DEVICES`) are the signal to watch.
- Swapping one LLM HEF for another inside the same process broke the device (`HAILO_TIMEOUT`, then `HAILO_INVALID_OPERATION`). Start a new child to change models.

## License

Apache-2.0, see [LICENSE](https://github.com/a96020183/ugen300-watchdog/blob/main/LICENSE).
