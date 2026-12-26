# hailo-doctor and ugen300-watchdog

[![tests](https://github.com/a96020183/ugen300-watchdog/actions/workflows/tests.yml/badge.svg)](https://github.com/a96020183/ugen300-watchdog/actions/workflows/tests.yml)
[![licence](https://img.shields.io/badge/licence-Apache--2.0-blue)](https://github.com/a96020183/ugen300-watchdog/blob/main/LICENSE)

Two unofficial tools for Hailo AI chips: Raspberry Pi AI HAT+ and AI HAT+ 2, Hailo-8, Hailo-8L, Hailo-10H and ASUS UGen300.

- **`hailo-doctor`** is one command that only reads. It looks at the device, the driver, the versions and your error message, and says what does not fit together.
- **`ugen300_watchdog`** is a Python library. It keeps your app answering from a CPU model that you provide while the chip hangs, is unplugged or runs hot. [Jump to it](#the-watchdog).

## Chip not working? Start here

These lines install nothing:

```
git clone --depth 1 https://github.com/a96020183/ugen300-watchdog
cd ugen300-watchdog
python3 -m hailo_doctor                    # device, driver, versions, firmware
python3 -m hailo_doctor --text error.txt   # or explain an error that you saved to a file
```

On Windows type `python` instead of `python3`. Python 3.9 or newer, no other packages.

```
$ python3 -m hailo_doctor --text error.txt
Found: chip hailo8, driver 4.20.0, HailoRT 4.23.0

Most likely cause: The PCIe driver (4.20.0) and the HailoRT library (4.23.0) are different versions
  HailoRT refuses to talk to a driver of another version. On a Raspberry Pi the usual reason: the
  kernel image ships its own older driver, and the new one was never built because dkms is missing.
  Based on:
     [HailoRT] [error] CHECK failed - Driver version (4.20.0) is different from library version (4.23.0)
     ...
  What to do:
     $ dkms status
     $ sudo apt install dkms      <- changes the system
     $ sudo apt install --reinstall hailo-all      <- changes the system
     ...
  Source: https://community.hailo.ai/t/18373 ...
```

The input here is the first post of [that forum thread](https://community.hailo.ai/t/18373), and the output is shortened.

- It only reads. Commands that would change your system are printed and marked. It never runs them.
- Nothing is sent anywhere.
- It names a cause only when a message or a version number points to one, with a link to where that was seen. Otherwise it says that it does not know, and lists the commands whose output would help.
- It can be wrong, see [how often it is right](#how-often-is-it-right).
- It does not cover compiling models.

**Status: alpha.** hailo-doctor has run on Windows and Linux without a chip, and on text from forum threads. It has not run on a Raspberry Pi, because I do not own one. If you run it there, working or broken, please [send the report](https://github.com/a96020183/ugen300-watchdog/blob/main/CONTRIBUTING.md).

## A report for your question on the forum

```
python3 -m hailo_doctor --run python app.py --hef m.hef  # run your command, then write hailo-report.md
python3 -m hailo_doctor --report report.md               # the report without running anything
```

`--run` shows your program as usual. When it ends, or when you press Ctrl+C, the report holds:

- the command, how it ended, and its output (the first 60 and last 200 lines)
- the new lines in HailoRT's own log file
- which chip the `.hef` file was built for
- the system, the driver and library versions, the firmware, the PCIe link and the kernel log

Your own command does whatever it always does; only the checks are read-only. Names, addresses, serial numbers and passwords are removed as far as they are recognised, so read the report before you post it.

Why a report: in 118 of 383 fault threads on Hailo's forum from 2024 to 2026, a helper first had to ask for more, such as the full error, the model file or the versions. Recent posts more often include this already: of 13 fault threads since November 2026, one was asked for more, and 5 had no reply from anyone else.

## How often is it right

The rules are written from forum threads and issues with a known answer, and each rule links them ({R} rules, {T} forum threads). On those it repeats the known answer, which proves little.

On 60 forum threads that it had not seen, an earlier version named the right cause in about half of the roughly 29 faults with a known answer, and a wrong cause in 5 of the 60. That scoring was not independent, and the rules have changed since, partly because of those threads.

How these numbers were made, and the lists of threads, are in [docs/evidence.md](https://github.com/a96020183/ugen300-watchdog/blob/main/docs/evidence.md).

## Install the command

```
pipx install git+https://github.com/a96020183/ugen300-watchdog
hailo-doctor
```

`pip install` works too, but Raspberry Pi OS and other new Linux systems refuse it outside a virtual environment.

`--json` is for scripts. For Claude Code, Codex and similar assistants there is a skill in [`skills/hailo-doctor`](https://github.com/a96020183/ugen300-watchdog/blob/main/skills/hailo-doctor/SKILL.md).

## Other tools

[hailo_installer](https://github.com/giladnah/hailo_installer) also checks a Linux setup and can repair it. The doctor in [hailo-rpi5-custom-yolo](https://github.com/baig1102/hailo-rpi5-custom-yolo) is made for the Pi 5 with a Hailo-8L. Hailo's own [check_installed_packages.sh](https://github.com/hailo-ai/hailo-apps/blob/main/scripts/check_installed_packages.sh) compares versions on Linux. This one adds checks for Windows and the UGen300 (not yet run with the stick plugged in), error text that somebody pasted, and a report with the private details it recognises removed.

## The watchdog

Seen in [RobinSave](https://github.com/a96020183/RobinSave), an offline app on an ASUS UGen300 with HailoRT 5.3.2 on Windows (the version on ASUS's support page):

- A generation that gave no answer within our time limit. pyHailoRT holds the GIL while it generates, so the stuck call also freezes the other threads of the process.
- `release()` hanging when the device is re-opened inside the same process.
- Some USB-C ports only give 1.5 A. HailoRT then warns that the stick may run in reduced-performance mode.
- On a passive-cooled stick, long runs get hot.

**Try a newer HailoRT first.** 5.5.0 came out on 2026-10-28. Two users report that their hangs went away after an upgrade: one on a Raspberry Pi AI HAT+ 2 (5.1.1 to 5.4.0, [thread](https://community.hailo.ai/t/19950)), one on a UGen300 on Linux (5.3.0 to 5.5.0, [notes](https://github.com/duan78/ugen300-lab/blob/main/docs/HAILORT-5.5.0-UPGRADE.md)). Neither is the same failure as above, and the measurements here have not been repeated on 5.5.0. Going by the source code, a generation still holds the GIL in 5.5.0, while `VDevice.release()` no longer does.

What the watchdog does:

| | |
|---|---|
| **Child process** | Everything that touches the stick lives in one child process. The main process sends one call at a time. |
| **Kill and restart** | A call with no answer inside its budget kills the child. That call goes to your CPU model. A new child starts in the background, and calls go back to the chip when it is up. |
| **Hedge** | If the chip has not answered within its usual slowest time, the CPU answers the same input now. The late chip answer is dropped. |
| **Heartbeat and heat** | The chip temperature is read every 10 s when no call runs. A child that died while idle is replaced before the next call. Above `hot_c` (or when HailoRT reports throttling), the methods you mark `offload` go to the CPU until the chip cools. |
| **Say when a restart is not enough** | After `wedged_after` failed restarts in a row, or when the child cannot be killed, `health()['wedged']` turns true and `on_wedged(health)` is called once, so that a person can re-plug it or cut the power. |
| **Give up politely** | After more than `max_restarts` failures in `restart_window_s` the chip is left alone, and `health()` says so. The CPU keeps answering. |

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

`my_app.chip:build` runs **inside the child**. It returns an object whose methods you call by name, plus an optional `release()`. With `Supervisor(None, ...)` instead of `open_chip()` the app starts on the CPU and opens the chip in the background, so it also starts when the stick is not plugged in. A fuller example is in [`examples/speech_and_llm.py`](https://github.com/a96020183/ugen300-watchdog/blob/main/examples/speech_and_llm.py).

Install it into the environment of your app with `pip install git+https://github.com/a96020183/ugen300-watchdog`. On a Raspberry Pi, make that environment with `python3 -m venv --system-site-packages`, or it will not see the Hailo packages from apt.

Measured in RobinSave on a real UGen300, before this package existed: 12.7 hours without a restart, and no call lost when the stick was pulled five times. The full table with its raw files, what to expect on a Raspberry Pi AI HAT+ 2, and four things the real device taught me are in [docs/watchdog.md](https://github.com/a96020183/ugen300-watchdog/blob/main/docs/watchdog.md).

## What has been tested where

| | hailo-doctor | watchdog |
|---|---|---|
| Windows + ASUS UGen300 (USB) | not yet with the stick | stand-in chip; the same design was measured in RobinSave |
| Windows, Linux x86-64, Linux arm64 (CI) | rules, collecting, private details; no chip | stand-in chip |
| Raspberry Pi 5 + AI HAT+ or AI HAT+ 2 | not yet, reports welcome | not yet, reports welcome |

To check the watchdog on your own device, clone the repo and run `python tools/real_device_check.py --hef your_model.hef`. It makes 200 calls, kills the child 5 times, lets 2 calls run past their time limit, and writes a JSON report. Failures are as useful as passes.

## Contributing

`python -m unittest discover -s tests` runs all tests. They use a stand-in chip, so no Hailo device is needed.

Reports from hardware that I do not have are the most useful contribution, see [CONTRIBUTING.md](https://github.com/a96020183/ugen300-watchdog/blob/main/CONTRIBUTING.md). Changes per version are in [CHANGELOG.md](https://github.com/a96020183/ugen300-watchdog/blob/main/CHANGELOG.md).

## Where this comes from

In 2026 we built RobinSave for an ASUS competition, and the stick sometimes hung in the middle of a sentence. I wrote the watchdog first, then the checks I wished I had had. I maintain this alone in my spare time.

Apache-2.0, see [LICENSE](https://github.com/a96020183/ugen300-watchdog/blob/main/LICENSE). Not affiliated with Hailo, Microchip, ASUS or Raspberry Pi. Product names belong to their owners and are used only to say what the tools work with.
