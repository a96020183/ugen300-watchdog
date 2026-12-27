# How to find the cause

1. Read the person's own words first: what did they do, what did they expect, what changed last (update, new kernel, new board, new model)?
2. Read the output of `hailo-doctor`. It matches messages and version numbers and does not understand sentences. A finding with `confidence` "stated" repeats what a message says, which is not always the root of the problem. "possible" is a guess. If a finding does not fit what the person describes, drop it.
3. No fitting finding? Look through the causes in `causes.md` for one that explains **every** symptom in the report, not just one word of it.
4. Still nothing? Use your own knowledge of Linux, Python, Docker and GStreamer. Many reports are not about Hailo at all: a wrong path, a missing Python package, a bug in the person's code, a camera setting.
5. The first error in a log is the cause, later ones are its consequences. "Failed to write file hailo8_board_cfg.bin" is always harmless.
6. Name one cause when the evidence points to one. If two causes are equally likely, say so and ask for the one output that separates them.
7. Before you answer, separate what the report shows from what you assume. If the cause rests on a value nobody posted (which chip, which file, which version), or the error itself is only in a screenshot, you do not know yet: ask for that value. A handbook entry that merely resembles the report is a question to ask, not an answer.

## Facts that are often mixed up

- Hailo-8 and 8L (AI Kit, AI HAT+): HailoRT 4.x, driver `hailo_pci`, branch `hailo8`. Hailo-10H (AI HAT+ 2, UGen300): HailoRT 5.x, driver `hailo1x_pci`, branch `master`. They cannot be mixed.
- Driver, library, Python package and, in Docker, the library inside the container must have exactly the same version.
- Raspberry Pi OS Trixie ships HailoRT 4.23 (`hailo-all`) and 5.1.1 (`hailo-h10-all`). Bookworm stays at 4.20. Other systems download from the Hailo Developer Zone.
- Versions that belong together: Dataflow Compiler 3.30 / HailoRT 4.20 / TAPPAS 3.31, 3.31 / 4.21, 3.32 / 4.22 / TAPPAS 5.0.0, 3.33 / 4.23 / TAPPAS 5.1.0. For Hailo-10H all numbers are 5.x.
- A HEF for Hailo-8L also runs on a Hailo-8, slower. A HEF for Hailo-8 does not run on an 8L. Nothing moves between 8 and 10H.
- Frigate contains its own HailoRT. The host driver has to follow Frigate, not the newest release.
