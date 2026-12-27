# Where the numbers come from

Every number about the forum and about how often `hailo-doctor` is right is explained here, with the thread ids, so that anybody can check it. The forum threads themselves are public, at `https://community.hailo.ai/t/<id>`. Their text is not copied into this repository.

A language model (Claude) did the reading and labelling. I did not label the threads by hand.

## How often helpers have to ask for more

**530 threads, January 2024 to November 2026.** File: [data/labels_530.csv](data/labels_530.csv).

- *Which threads:* threads with at least one reply whose title sounds like a fault ("error", "not found", "driver", "crash" and similar) and not like a question about compiling a model. This is a filter, not a random sample of the forum.
- *How:* the model read each whole thread and recorded what it is about, and whether somebody other than the asker asked for more information in order to find the problem. For every "yes" it had to copy the sentence. A script then checked that the sentence really is in that thread: 118 of 118 were.
- *Second reading:* a different model had labelled the same threads earlier, with a slightly different instruction. The two agree on 518 of 530 about whether more was asked for.

| | |
|---|---|
| About something broken | 383 |
| ... where a helper first asked for more | 118 (31 %) |
| ... and the asker never posted again | 38 |

What was asked for most: the full error output (22), the model file or its details (18), the firmware answer (14), the operating system (13), the code (12), the exact command (11). In 52 threads there was also something that fits no list, such as "please share more details" or a question about one particular step.

**57 threads since 1 November 2026.** File: [data/labels_since_2026-11.csv](data/labels_since_2026-11.csv). Here it is every new thread, with no filter, read on 26 December 2026.

| | |
|---|---|
| About something broken | 13 |
| ... where a helper asked for more | 1 |
| ... with no reply from anybody else | 7 |

The two sets were chosen in different ways, so the percentages should not be compared closely. Some of the seven are reports in which the author already gives the solution, for example 19924 and 20029.

## How often hailo-doctor is right

What the tool sees is the title and the first post, which is what somebody has in hand when they first ask for help. What it is compared with:

1. Two separate readings of the whole thread write down the cause and the fix, and a third one checks both against the text. None of them sees the tool. A thread only counts when the thread itself settles the cause.
2. Two separate judges then compare the first cause that the tool names with that answer. They are not told which tool or version it comes from. If they disagree, a third one decides.
3. *Right* means the same cause, or steps that would fix the problem. A cause that is only in the same area is *wrong*.

All of these are runs of the same model (Claude Opus), not people.

**Result.** File: [data/scores.csv](data/scores.csv), one line per thread. Threads about compiling a model are not scored, because the tool does not cover that.

| Set | Version | Settled answer | Right | Wrong | Says it does not know |
|---|---|---|---|---|---|
| 36 forum threads, sealed | commit 5c3df01, just before 0.3.0 | 16 | 2 | 3 | 11 |
| ... only those about something broken | | 12 | 2 | 3 | 7 |
| 60 forum threads | commit 6812fbd, 22 December 2026 | 28 | 5 | 5 | 18 |
| 69 GitHub issues | commit c5295f9, 26 December 2026 | 52 | 3 | 5 | 44 |

So on a first post alone the tool mostly says that it does not know, and when it does name a cause, that cause is wrong about as often as it is right. In the other 20 sealed threads (15 end without a settled cause, 5 are about compiling a model), it named a cause in 6. Those were not scored.

The tool gives each cause a number for how directly the text says it. The three sets together, although they were run with different versions:

| | Right | Wrong |
|---|---|---|
| 80 or more: a message or a version number says it | 10 | 7 |
| Below 80: a guess from similar reports | 0 | 6 |

Even a message that is read correctly is often not the root cause. The guesses below 80 were never right, so 0.3.0 no longer calls them a cause. It says that it does not know, and lists them as worth checking.

How the sets were chosen:

- *Sealed 36:* 40 threads drawn at random on 22 December from forum threads that had not been read, whose title sounds like a fault. They were left unread until the rules were finished. Four were taken out before the test, because by then I had come across them while working on the rules. The test ran once, and the rule was to publish the result whatever it was.
- *Forum 60:* the version was saved first and then tested on threads that it had not seen.
- *GitHub 69:* issues that mention Hailo in the repositories of Frigate, Raspberry Pi (rpicam-apps, linux, picamera2) and Hailo's code examples. They had been used before to test something else, but at that commit no rule had been written from them. Two that it got wrong became rules afterwards.

After the sealed test I read its threads and changed or added rules because of eight of them. The released version therefore answers some of these threads better, but that is not a new result, and there is no fresh set yet to measure it with.

## What the report would have contained

For the 118 threads where a helper asked for more, this compares what was asked for with what `hailo-doctor --run` writes into its report. It is a comparison of lists. Nobody ran the tool on those computers. Counted as "in the report" are all kinds of request except the code, the container setup, temperature or load, and whatever fits no list.

| | |
|---|---|
| At least one of the things asked for is in the report | 88 of 118 |
| Everything asked for is in the report | 55 of 118 |
| The same, not counting requests about the model file (the report has its size and what `parse-hef` says, not the file) | 79 and 47 of 118 |

What it cannot supply is mostly the asker's code, what exactly they did, and answers to questions such as "does it also happen with another model?".

## What this does not show

- The sets are small. One thread more or less moves the result by several percent.
- Threads on a forum are the harder cases. Somebody who finds "driver version is different from library version" with a search engine does not open a thread.
- The rules come from the same forum. Problems that nobody has posted yet are not in them.
- It says nothing about `hailo-doctor` on a computer with a chip, where it can look for itself instead of reading a post. That has not been measured. It has run on one such computer, a Windows notebook with a UGen300, on 28 December 2026. There it called the working setup healthy and named a missing model file. When another program held the stick, and when `hailortcli run` refused the chip, it gave no cause. Both have a rule since then.
