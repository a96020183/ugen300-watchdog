---
name: hailo-doctor
description: Find out why a Hailo-8, Hailo-8L, Hailo-10H, Raspberry Pi AI HAT+ or ASUS UGen300 is not detected, does not install, reports a version mismatch or a HAILO_ status code, hangs or gets slow. Use before suggesting any reinstall, and whenever terminal output, dmesg or a HailoRT error is pasted. Not for compiling models.
---

# hailo-doctor

Hailo has two product lines that do not mix: Hailo-8/8L use HailoRT 4.x (driver `hailo_pci`), Hailo-10H uses HailoRT 5.x (driver `hailo1x_pci`). Most bad advice comes from mixing them. Run the tool first; do not answer from memory.

## Steps

1. On the computer with the chip: `hailo-doctor --json`. For pasted output: save it to a file and run `hailo-doctor --text FILE --json`.
   Not installed? `pip install git+https://github.com/a96020183/ugen300-watchdog` (`pipx install ...` on Raspberry Pi OS and other systems that refuse pip), or in a clone of the repository `python -m hailo_doctor`.
   A program fails? `hailo-doctor --run <the command>` runs it and writes hailo-report.md with the output, the HailoRT log and the chip the model file was built for. Ask before you run a command that the user has not run already.
2. Read `verdict`:
   - `healthy`: the installation is fine. Look at the user's own code.
   - `diagnosis`: use `findings[0]`. `score` 90 and more: the message itself says it. 60 to 89: the usual cause, so confirm it with the `look` steps before changing anything.
   - `unknown`: say that you do not know yet. Ask for the commands in `missing`, run the tool again with their output. `hints` are only ideas.
   - `out-of-scope`: the question is about compiling a model. Use the Hailo Model Zoo and Dataflow Compiler guides.
3. Steps have a `kind`:
   - `look` only reads. You may run it.
   - `change` modifies the system. Show the command, say what it does, and wait for the user's yes.
   - `note` is information.
4. After a fix, run `hailo-doctor` again and compare.

No fitting finding? [method.md](method.md) says how to go on, [causes.md](causes.md) lists the known causes (long: search it, do not read it all).

## Rules

- Driver, HailoRT library and Python package must have the same version, from the same source (apt of Raspberry Pi OS, or the Hailo Developer Zone, not both).
- `status_codes` in the output holds the official meaning of every HAILO_ number. Do not guess them.
- A HEF file only runs on the chip type it was compiled for.
- Give the user the link in `sources`, so that they can check it.
- Before posting output anywhere, use `hailo-doctor --report`. It removes names, addresses and serial numbers. Let the user read it first.
