# Changelog

Versions follow [semantic versioning](https://semver.org/). Before 1.0, a minor version may change the interface.

## 0.3.1 (2027-01-01)

### Added

- `hailo-doctor` recognises a stick that answers and refuses every new connection (`HAILO_INVALID_OPERATION`, "Failed to connect to USB device on port").
- `hailo-doctor` knows that the memory settings for the Hailo-10H board with SKU-ID 9 changed between 5.3.0 and 5.4.0. It now says to try the newer version before the module goes back to the shop.
- `docs/watchdog.md`: a warning about the order of release. A physical device object that is still held when the VDevice is released can leave the stick refusing every connection. The package itself does not do this.
- README: a picture of a real run on the UGen300, with the recorded text next to the raw files.
- `tools/thermal_ab.py` and its result: 3,264 temperature readings under load did not drop the USB connection.

### Fixed

- Two pieces of advice said that `pcie_aspm=off` switches PCIe power saving off. It does not: it tells the kernel to leave the BIOS setting alone. They now name `pcie_aspm.policy=performance`.
- "Failed reading device BARs" after the firmware had loaded was explained as a missing memory window. The chip had worked before, so this is a lost link, and the text now says so.

## 0.3.0 (2026-12-28)

### Added

- `hailo-doctor`: checks the device, the driver, the library, the firmware and the Python package on this computer, and says whether they fit together. It only reads.
- `hailo-doctor --run <command>`: runs your command and writes one report with the command, its output, the model file, the new lines in HailoRT's log and the versions.
- `hailo-doctor --text <file>`: explains output that somebody pasted. Works without a chip.
- "What the output says" is only used when a message or a version number states it. Everything less certain is listed as worth checking, after "I do not know the cause".
- `hailo-doctor --report`: the same report without running anything. Names, addresses, serial numbers and passwords are removed as far as they are recognised.
- A skill for coding assistants in `skills/hailo-doctor`.
- `docs/evidence.md`: how the numbers in the README were made. `docs/watchdog.md`: the measurements on a real device, each with its raw file.
- `tools/llm_check.py` and `tools/soak_check.py`: kill the child while a language model answers, and every two minutes for an hour. The results from a real UGen300 are in `docs/watchdog.md`.
- `tools/real_device_check.py` now also lets calls run past their time limit, and `--from-cpu` checks that an app starts without the stick.
- `Supervisor(None, ...)`: the app starts on the CPU and opens the chip in the background, also when the device is not plugged in.
- `Supervisor.retry()`: tries the chip again after it was given up, for example when somebody has re-plugged it.
- `CannotSend`: raised when an argument cannot be sent to the child process. It no longer counts as a fault of the chip.

### Fixed

- A child that does not read could block the caller without a limit when a large input was sent. Sending now counts against the budget.
- After an interrupted call, the next call could receive the answer to the old one. Answers are now matched by number.
- A child that cannot be killed no longer blocks the end of your program, and no second process is started while it holds the device.
- Ctrl+C no longer kills the child in the middle of a call.
- A call that finds the device busy, and an input that both the chip and the CPU refuse, no longer lead to a restart.
- A CPU spare that failed to load is tried again, and the error says why it failed.
- The chip temperature was never read: pyHailoRT had already closed the device. So `hot_c` had no effect in 0.1.0 and 0.2.0, except for objects with a `thermal()` of their own. Found on a real UGen300.
- One bad temperature reading no longer ends the heartbeat.
- An app that never pauses now gets a temperature reading too. Before, it had no protection against heat at all.
- A hot chip is used as long as the CPU spare is not ready. Before, such a call failed.

## 0.2.0 (2026-12-21)

### Added

- `health()['wedged']` and `on_wedged`: tell a person when restarting the child does not bring the chip back.
- `tools/real_device_check.py`: checks the package on a real chip and writes a JSON report.
- Tests in CI on Linux x86-64, Linux arm64 and Windows, with Python 3.9 and 3.13.
- Apache-2.0 licence and pip packaging.

## 0.1.0 (2026-11-29)

- First version: the chip runs in a child process, a stuck call kills the child, the CPU answers meanwhile. Hedging, heartbeat and heat offload.
