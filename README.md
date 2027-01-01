# hailo-doctor and ugen300-watchdog

[![tests](https://github.com/a96020183/ugen300-watchdog/actions/workflows/tests.yml/badge.svg)](https://github.com/a96020183/ugen300-watchdog/actions/workflows/tests.yml)
[![licence](https://img.shields.io/badge/licence-Apache--2.0-blue)](https://github.com/a96020183/ugen300-watchdog/blob/main/LICENSE)

Two unofficial tools for Hailo AI chips: Raspberry Pi AI HAT+ and AI HAT+ 2, Hailo-8, Hailo-8L, Hailo-10H and ASUS UGen300.

- **`hailo-doctor`** gathers what forum helpers ask for (device, driver, versions, firmware, logs) into one report that you can post, and flags versions that do not match. Its checks only read.
- **`ugen300_watchdog`** is a Python library. It keeps your app answering from a CPU model that you provide while the chip hangs, is unplugged or runs hot. [Jump to it](#the-watchdog).

![A terminal. First, hailortcli fw-control identify prints a list of errors: Failed to open USB device, LIBUSB_ERROR_ACCESS, HAILO_LIBUSB_FAILURE(98). Then hailo-doctor says what they mean: something else already holds the chip, over USB only one program can open it at a time, so close the other program and try again.](https://raw.githubusercontent.com/a96020183/ugen300-watchdog/main/docs/images/hailo-doctor-busy.png)

Recorded on my UGen300 while another program was using it. The errors look like a driver fault, and the driver is fine. [The full text](https://github.com/a96020183/ugen300-watchdog/blob/main/docs/data/ugen300_2026-12-28/busy.txt).

## Chip not working? Start here

Nothing is installed:

```
git clone --depth 1 https://github.com/a96020183/ugen300-watchdog
cd ugen300-watchdog
python3 -m hailo_doctor
```

That checks whether the device, driver, library and firmware fit together. More ways to use it:

```
python3 -m hailo_doctor --run <your command>    # run your program, then write hailo-report.md for the forum
python3 -m hailo_doctor --text error.txt        # explain an error that you saved to a file
sudo dmesg | python3 -m hailo_doctor --text -   # or pipe it in
```

On Windows type `python` instead of `python3`. Python 3.9 or newer, no other packages.

```
$ python3 -m hailo_doctor --text error.txt
Found: chip hailo8, driver 4.20.0, HailoRT 4.23.0

What the output says: The PCIe driver (4.20.0) and the HailoRT library (4.23.0) are different versions
  HailoRT refuses to talk to a driver of another version. On a Raspberry Pi the usual reason: the
  kernel image ships its own older driver, and the new one was never built because dkms is missing.
  Based on:
     ...
     [HailoRT] [error] CHECK failed - Driver version (4.20.0) is different from library version (4.23.0)
     ...
  What to do:
     $ dkms status
     $ sudo apt install dkms      <- changes the system
     $ sudo apt install --reinstall hailo-all      <- changes the system
     ...
  Source: https://community.hailo.ai/t/18373 ...
```

The input is the first post of [that forum thread](https://community.hailo.ai/t/18373), and the output is shortened. This is a clear case. Most posts are not: see [how often it finds the cause](#how-often-does-it-find-the-cause).

- "What the output says" repeats a message or a version number, nearly always with a link to the thread it comes from. Otherwise the tool says that it does not know, and lists what is worth checking and which commands would help.
- Its checks change nothing. Commands that would change your system are printed and marked, never run. Nothing is sent anywhere.
- It does not repair the chip, and it does not cover compiling models.
- It often does not know the cause, and it can be wrong.

**Status: alpha.** Both tools have run on one real device, my UGen300 on a Windows 10 notebook. Everything else was tested without a chip, or on text from forum threads. I do not own a Raspberry Pi. If you have one, or any other Hailo chip, working or broken, [one run would help a lot](https://github.com/a96020183/ugen300-watchdog/issues/5).

## A report for your question on the forum

```
python3 -m hailo_doctor --run python app.py --hef m.hef   # your own command goes after --run
python3 -m hailo_doctor --report report.md                # the report without running anything
```

`--run` shows your program as usual. When it ends, or when you press Ctrl+C, the report holds:

- the command, how it ended, and its output (the first 60 and last 200 lines)
- the new lines in HailoRT's own log file
- which chip the `.hef` file was built for
- the system, the driver and library versions, the firmware, the PCIe link and the kernel log

Your own command does whatever it always does; only the checks are read-only. On Windows, a C or C++ program that crashes can lose its last lines. Names, addresses, serial numbers and passwords are removed as far as they are recognised, so read the report before you post it.

Why a report: in 118 of 383 fault threads on Hailo's forum (2024 to 2026), a helper first had to ask for more, such as the full error, the model file or the versions, and in 38 of those the asker never posted again. Going by the lists, this report would have held everything that was asked for in 55 of the 118, and part of it in 33 more. Newer threads may differ: of 13 fault threads since November 2026, one was asked for more, and seven had no reply at all.

## How often does it find the cause

From an error text alone: not often. I kept 36 forum threads unread until the rules were finished, and tested once. 16 of them have a settled answer and are not about compiling a model. On those it named the right cause in 2, a wrong one in 3, and said that it does not know in 11. Two older sets gave a similar picture. So use the report, and open the linked thread before you change anything.

On the computer itself it reads the versions instead of guessing them from a post. How much that helps has not been measured.

The rules come from forum threads and issues with a known answer, and nearly every rule links them (133 rules, 242 forum threads). That it answers those threads proves little.

How these numbers were made, with the thread ids and every single result, is in [docs/evidence.md](https://github.com/a96020183/ugen300-watchdog/blob/main/docs/evidence.md).

## Install the command

```
pipx install git+https://github.com/a96020183/ugen300-watchdog
hailo-doctor
```

`pip install` works too, but Raspberry Pi OS and other new Linux systems refuse it outside a virtual environment.

`--json` is for scripts. For Claude Code, Codex and similar assistants there is a skill in [`skills/hailo-doctor`](https://github.com/a96020183/ugen300-watchdog/blob/main/skills/hailo-doctor/SKILL.md).

## Other tools

[hailo_installer](https://github.com/giladnah/hailo_installer) also checks a Linux setup and can repair it. The doctor in [hailo-rpi5-custom-yolo](https://github.com/baig1102/hailo-rpi5-custom-yolo) is made for the Pi 5 with a Hailo-8L. Hailo's own [check_installed_packages.sh](https://github.com/hailo-ai/hailo-apps/blob/main/scripts/check_installed_packages.sh) compares versions on Linux. This one adds checks for Windows and the UGen300, error text that somebody pasted, and a report with the private details it recognises removed.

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
| **Heartbeat and heat** | The chip temperature is read every 10 s when no call runs, and about every 30 s between two calls of an app that never pauses. A child that died while idle is replaced before the next call. Above `hot_c` (or when HailoRT reports throttling), the methods you mark `offload` go to the CPU until the chip cools. |
| **Say when a restart is not enough** | After `wedged_after` failed restarts in a row, or when the child cannot be killed, `health()['wedged']` turns true and `on_wedged(health)` is called once, so that a person can re-plug it or cut the power. |
| **Give up politely** | After more than `max_restarts` failures in `restart_window_s` the chip is left alone, and `health()['gave_up']` says so. The CPU keeps answering. `retry()` tries the chip again, for example after somebody re-plugged it. |

```python
from ugen300_watchdog import ChipProcess, Supervisor, Watch

def open_chip():
    return ChipProcess('my_app.chip:build', {'hef': 'models/x.hef'}, budgets={'transcribe': 8})

if __name__ == '__main__':                  # needed: the child process imports this file again
    sup = Supervisor(open_chip(), make_spare=MyCpuModels, remake=open_chip,
                     hedge_s={'transcribe': 3.0}, offload={'detect'})
    watch = Watch(sup)                      # reads the temperature, notices a dead child
    text = sup.call('transcribe', audio)    # chip, or the CPU while the chip recovers
    print(sup.health(), watch.summary())
    sup.release()
```

`my_app.chip:build` runs **inside the child**. It returns an object whose methods you call by name, plus an optional `release()`. With `Supervisor(None, ...)` instead of `open_chip()` the app starts without the chip and opens it in the background, so it also starts when the stick is not plugged in. Until your CPU model has loaded, `call()` raises `SupervisorSwitching`: catch it and try again. A fuller example is in [`examples/speech_and_llm.py`](https://github.com/a96020183/ugen300-watchdog/blob/main/examples/speech_and_llm.py).

Install it into the environment of your app with `pip install git+https://github.com/a96020183/ugen300-watchdog`. On a Raspberry Pi, make that environment with `python3 -m venv --system-site-packages`, or it will not see the Hailo packages from apt.

Measured on a real UGen300: in two runs of one hour without a pause, the child process was killed 58 times and once the USB connection to the chip dropped unexpectedly. None of the 687,622 calls was lost (the CPU side was a stand-in). Before this package existed, the same design in RobinSave ran 12.7 hours without a restart, and lost no call when the stick was pulled five times. The tables with their raw files, what to expect on a Raspberry Pi AI HAT+ 2, and what the real device taught me are in [docs/watchdog.md](https://github.com/a96020183/ugen300-watchdog/blob/main/docs/watchdog.md).

## What has been tested where

| | hailo-doctor | watchdog |
|---|---|---|
| Windows 10 + ASUS UGen300 (USB), HailoRT 5.3.2 | one notebook: working, model file missing, stick held by another program | one notebook: killed and late calls, two runs of one hour; pulling the stick only in RobinSave |
| Windows, Linux x86-64, Linux arm64 (CI) | rules, collecting, private details; no chip | stand-in chip |
| Raspberry Pi 5 + AI HAT+ or AI HAT+ 2 | not yet, reports welcome | not yet, reports welcome |

To check the watchdog on your own device, clone the repo and run `python tools/real_device_check.py --hef your_model.hef`. It makes 200 calls, kills the child 5 times, lets 2 calls run past their time limit, and writes a JSON report.

## Contributing

`python -m unittest discover -s tests` runs all tests. They use a stand-in chip, so no Hailo device is needed.

Reports from hardware that I do not have are the most useful contribution, see [CONTRIBUTING.md](https://github.com/a96020183/ugen300-watchdog/blob/main/CONTRIBUTING.md). Changes per version are in [CHANGELOG.md](https://github.com/a96020183/ugen300-watchdog/blob/main/CHANGELOG.md).

## Where this comes from

In 2026 we built RobinSave for an ASUS competition, and the stick sometimes hung in the middle of a sentence. I made the watchdog first, then the checks I wished I had had. I maintain this alone in my spare time.

Both tools were written with an AI coding assistant (Claude Code), including the rules, which it drafted from the linked threads. I have not been able to try most of the rules on real hardware.

Apache-2.0, see [LICENSE](https://github.com/a96020183/ugen300-watchdog/blob/main/LICENSE). Not affiliated with Hailo, Microchip, ASUS or Raspberry Pi. Product names belong to their owners and are used only to say what the tools work with.
