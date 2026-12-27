# Contributing

The most useful thing you can send is a report from hardware I do not have. I have one ASUS UGen300 on Windows. I do not have a Raspberry Pi AI HAT+, an AI HAT+ 2 or a Hailo-8 M.2 module.

## Reports, in order of usefulness

1. **hailo-doctor was wrong, or said that it does not know.** Attach `hailo-report.md` and say what fixed the problem in the end. This becomes a rule and a test.
2. **hailo-doctor on a healthy device.** Run `hailo-doctor --report report.md` when everything works. This is how false alarms are found.
3. **The watchdog on a real chip.** `python tools/real_device_check.py --hef your_model.hef` takes about a minute and writes `real_device_check.json`. Failures are as useful as passes.

Read a report before you post it. The tool removes names, addresses and serial numbers that it recognises, and it can miss some. If it missed something, do not paste the text into an issue: describe what kind of text it was, or see [SECURITY.md](SECURITY.md).

## Changing a rule

Rules are in `hailo_doctor/rules_*.py`. A rule needs:

- a `source`: a link to where the message and its cause were confirmed, not only guessed
- a line in `CASES` in `tests/test_rules.py` with the text that triggers it. The tests fail when a rule has no example or no link
- wording that is as sure as the evidence. From `score` 80 on, the title may only repeat what the message says. Below 80 the tool says that it does not know the cause, and lists the rule as worth checking.
- no false alarm: `tests/test_false_alarms.py` holds made-up reports of computers on which everything works, and the tool must stay silent on all of them

After changing rules, run `python tools/make_causes.py` to rebuild the handbook in `skills/hailo-doctor/causes.md`.

A step that changes the system must be marked `change`. The tool prints such steps and never runs them.

## Tests

```
python -m unittest discover -s tests
```

No chip and no other packages are needed. CI runs the same on Linux and Windows.

This is maintained by one person in spare time. Small pull requests with one change each are the easiest to review.
