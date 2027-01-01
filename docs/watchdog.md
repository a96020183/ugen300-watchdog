# The watchdog on real devices

## Measured with this package on a real UGen300

28 December 2026, ASUS UX310UQ notebook, Windows 10, HailoRT and firmware 5.3.2, USB-C at 1.5 A. The first round ran the code of [commit 3990f3c](https://github.com/a96020183/ugen300-watchdog/commit/3990f3c). The second hour ran after the temperature fix that is in 0.3.0.

The CPU side was a stand-in that answers at once. So this shows that no call was lost and how soon the chip was back. It does not show how fast a CPU model answers.

| | Result | Raw file |
|---|---|---|
| 200 calls (YOLOX-Tiny) | all on the chip, 10.4 ms each | [short][m1] |
| Child killed in the middle of a call, 5 times | 0 calls lost; back on the chip in 0.9 to 1.1 s | [short][m1] |
| Call that runs past its limit of 3 s, 2 times | answered by the CPU side after 3.0 s; back on the chip in 0.9 to 1.0 s | [short][m1] |
| Child killed in the middle of an LLM generation (Qwen2-1.5B), 10 times | 0 calls lost; back on the chip in 9.9 to 10.8 s, because the model has to load again | [llm][m2] |
| Generation that runs past its limit of 3 s, 3 times | answered by the CPU side after 3.0 s; back on the chip in 9.8 to 10.0 s | [llm][m2] |
| One hour without a pause, child killed 29 times | 343,856 calls, 0 lost, 343,024 of them on the chip; back in 1.2 to 2.0 s; the slowest call took 3.2 s | [hour][m3] |
| A second hour, child killed 29 times, and once the USB connection dropped unexpectedly | 343,766 calls, 0 lost, 343,063 of them on the chip; back in 1.2 to 1.3 s; the slowest call took 1.8 s; 118 temperature readings, at most 44.5 °C | [hour 2][m5] |

**One failure was not made on purpose.** After 28 minutes of the second hour, HailoRT reported `HAILO_COMMUNICATION_CLOSED` (62) and then `LIBUSB_ERROR_IO` while the chip temperature was being read. The call that was waiting took 1.8 s and was answered by the CPU side. The watchdog started a new child, and the chip was answering again within the same minute: 29 kills, 30 recoveries in the file.

A temperature reading opens the physical device once more between two calls, so I suspected the reading. To test that, I read the temperature every half second for 30 minutes while YOLOX ran: 1,464 readings that opened the device each time, as this package does, and 1,800 readings with one device kept open. The connection never dropped ([thermal_ab][m6]). So I could not make it happen again, and I do not know the cause.

The slowest call of the first hour (3.2 s) has no explanation: nothing was logged, and the chip answered it.

In the first round the chip temperature could not be read, because pyHailoRT had already closed the device (see below), so `hot_c` had no effect. This is fixed since then ([first check after the fix][m4]). What happens above `hot_c` has only been tested with a stand-in chip.

Not tested with this package: pulling the stick. That was only done in RobinSave, below.

To repeat it: `tools/real_device_check.py`, `tools/llm_check.py`, `tools/soak_check.py` and `tools/thermal_ab.py`.

[m1]: https://github.com/a96020183/ugen300-watchdog/blob/main/docs/data/ugen300_2026-12-28/short.json
[m2]: https://github.com/a96020183/ugen300-watchdog/blob/main/docs/data/ugen300_2026-12-28/llm.json
[m3]: https://github.com/a96020183/ugen300-watchdog/blob/main/docs/data/ugen300_2026-12-28/hour.json
[m4]: https://github.com/a96020183/ugen300-watchdog/blob/main/docs/data/ugen300_2026-12-28/after_fix_3min.json
[m5]: https://github.com/a96020183/ugen300-watchdog/blob/main/docs/data/ugen300_2026-12-28/hour_2.json
[m6]: https://github.com/a96020183/ugen300-watchdog/blob/main/docs/data/ugen300_2026-12-28/thermal_ab.json

## Measured in RobinSave, before this package existed

These numbers were measured from 2026-11-29 to 12-01 with the same design inside [RobinSave](https://github.com/a96020183/RobinSave) ([`backends/chip_process.py`](https://github.com/a96020183/RobinSave/blob/main/backends/chip_process.py)), on the same notebook and stick.

Setup: ASUS UX310UQ notebook, Windows 10, HailoRT 5.3.2, USB-C at 1.5 A.

| | Result | Raw file |
|---|---|---|
| Kill the child in the middle of an LLM generation, then reopen | 10/10 usable without re-plugging; next open +2.5 s | [exit_modes][1] |
| `os._exit` without release, then reopen | 10/10 usable; next open +2.5 s | [exit_modes][1] |
| Normal release, then reopen | 10/10 usable; release about 2.9 s | [exit_modes][1] |
| 3 models on one VDevice (Whisper-Small, Qwen2.5-1.5B, YOLOX-Tiny), 100 rounds, one call at a time | 0 errors, 0 disconnects | [soak][2] |
| Child killed in the middle of a generation, 5 times | 0 calls lost: the CPU answered in 1.7 to 2.5 s; back on the chip in 72 s (three models to load) | [recovery][3] |
| Child killed in the middle of a call (speech and camera only, no LLM), 3 times | 0 calls lost: the CPU answered in 1.5 to 1.9 s; back on the chip in 6.9 to 7.2 s | [server_c_kill][4] |
| Stick pulled and plugged back in by hand, 5 times | 0 calls lost; back on the chip 9 to 50 s after Windows saw the stick again (the long ones were waiting time between tries) | [recovery_unplug][5], [server_c][6] |
| Overnight, 12.7 h, 2,961 rounds (speech and camera on the chip) | 0 disconnects, 0 errors, 0 restarts; chip max 41.4 °C, mean 37.4 °C (4,416 readings) | [overnight][7] |
| Throttling state | not readable on firmware 5.3.2 (`HAILO_UNSUPPORTED_FW_VERSION`), so heat is judged by temperature only. The author of [ugentop](https://github.com/realzombiegeek/ugentop) writes that firmware 5.5.0 does not report throttling either | [thermal_check][8] |

[1]: https://github.com/a96020183/RobinSave/blob/main/evaluation/results/hailo_exit_modes.json
[2]: https://github.com/a96020183/RobinSave/blob/main/evaluation/results/hailo_soak.json
[3]: https://github.com/a96020183/RobinSave/blob/main/evaluation/results/hailo_recovery.json
[4]: https://github.com/a96020183/RobinSave/blob/main/evaluation/results/hailo_server_c_kill.json
[5]: https://github.com/a96020183/RobinSave/blob/main/evaluation/results/hailo_recovery_unplug.json
[6]: https://github.com/a96020183/RobinSave/blob/main/evaluation/results/hailo_server_c.json
[7]: https://github.com/a96020183/RobinSave/blob/main/evaluation/results/hailo_overnight.json
[8]: https://github.com/a96020183/RobinSave/blob/main/evaluation/results/hailo_thermal_check.json

In the recovery files, `ROBINSAVE_CHIP_FAKE` is set to `hailo_harness:chip_qwen`. In spite of its name this is the real chip: it loads the normal backend and keeps the language model on the stick, where the app itself would have moved it to the CPU ([source](https://github.com/a96020183/RobinSave/blob/main/tools/hailo_harness.py)).

## What the real device taught me

- Do not fake an unplug with `pnputil /disable-device` while HailoRT holds the stick. Windows queues the disable for the next boot and the stick keeps working, then comes back disabled after the next replug or reboot.
- **Let go of every physical device object before you release the VDevice.** I left this out once on purpose, on 28 December 2026: I held the object from `vdevice.get_physical_devices()[0]`, released the VDevice, and tried to open the stick again, first from another program and then from the same one. Both failed with `HAILO_LIBUSB_FAILURE` (98). After I had let go of the object, and also after my program had ended, the stick refused every new connection with `HAILO_INVALID_OPERATION` (6) and "Failed to connect to USB device on port". In HailoRT's source code that status is the answer of the stick itself. It did not recover in the 9 minutes that I watched ([what I did][h1], [the 9 minutes][h2]). Seventeen hours later it worked again and passed the short check ([result][h3]). Nobody had unplugged it and Windows had not been restarted. But Windows' event log shows that the notebook had slept for 11 of those hours, and sleep can cut the power of a USB port. So this does not show that the stick recovers by itself. Whether a re-plug helps has not been tried. `read_thermal` in this package lets go after every reading, so the watchdog does not do this.
- Keep that object alive while you read the temperature. `vdevice.get_physical_devices()[0].control` on one line releases the device, and every later read fails. So: `dev = vdevice.get_physical_devices()[0]`, then `dev.control.get_chip_temperature()`, then `del dev`.
- Kernel-PnP event 1010 did not appear on a real unplug, so the app's own errors (`HAILO_LIBUSB_FAILURE`, `HAILO_OUT_OF_PHYSICAL_DEVICES`) are the signal to watch.
- On Windows, only one process can open the stick. Every other one gets `LIBUSB_ERROR_ACCESS` and `HAILO_LIBUSB_FAILURE` (98), which reads like a driver fault. `hailortcli scan` still lists the stick.
- `hailortcli run` refuses the Hailo-10H and points to `run2`.
- Releasing one LLM and loading another on the same VDevice broke the device (`HAILO_TIMEOUT`, then `HAILO_INVALID_OPERATION`), with Qwen2-1.5B and Qwen2.5-1.5B in either order. Start a new child to change models.

[h1]: https://github.com/a96020183/ugen300-watchdog/blob/main/docs/data/ugen300_2026-12-28/held_device.json
[h2]: https://github.com/a96020183/ugen300-watchdog/blob/main/docs/data/ugen300_2026-12-28/held_device_after.json
[h3]: https://github.com/a96020183/ugen300-watchdog/blob/main/docs/data/ugen300_2026-12-28/held_device_17h.json

## What it does not do

- When your app itself is killed from outside while a chip call hangs, the child stays behind and holds the device. End it by hand, or re-plug the stick.
- It does not repair the chip. A new process helps against a stuck runtime, not against a chip that needs its power cut.
- It does not notice a chip that only gets slower and slower.

## Raspberry Pi AI HAT+ 2: what to expect

I do not have one. This is from the forum.

Killing the child frees your app. It does not repair the chip. Hailo-10H users on the Pi have reported states that outlive the process:

- [The connection closes after about 5,000 frames](https://community.hailo.ai/t/19012) on HailoRT 5.1.1, and only cutting the power helped. 5.2.0 fixed it for inference alone, but not together with a USB camera. For this kind, the package is meant to keep your app answering from the CPU and to tell you that a person has to cut the power.
- [Throughput drops until a reboot](https://community.hailo.ai/t/19218) on 5.3.0. The same user did not see it on 5.1.1, and Hailo could not reproduce it. The package does not detect a slow drop; `hedge_s` only covers single calls that run late.
