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

What was asked for most: the full error output (22), the model file or its details (18), the firmware answer (14), the operating system (13), the code (12), the exact command (11).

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

{RESULTS}

## What this does not show

- The sets are small. One thread more or less moves the result by several percent.
- Threads on a forum are the harder cases. Somebody who finds "driver version is different from library version" with a search engine does not open a thread.
- The rules come from the same forum. Problems that nobody has posted yet are not in them.
- It says nothing about `hailo-doctor` on a computer with a chip, where it can look for itself instead of reading a post. That has not been measured.
