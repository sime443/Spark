# The theatre log

Felt stops the moon leaking through a stage curtain. After the crew folds it, only a woven liner passes the next test. **Can Spark find the correction without bringing back the old advice?**

From the **Spark** directory run this with Python 3.11 or newer. Use `python3` if needed.

```sh
python -I -B -S laboratory/replay.py
```

All the notes and questions are fictional. The command uses the standard library and Spark's [recall interface](../hive/hiveapp/recall_policy.py). It needs no setup, server, network, model or workspace. Output goes to the terminal.

## Read the evidence

Each row shows a question time, the wanted source, an obsolete source if there is one, and the sources picked in order by each method. A `+` marks a hit and `!` marks obsolete advice. No `+` means a miss. A dash in a method's column means it offered nothing.

- At **6** and **9** the question is identical. Graph keeps picking the felt at 2. At 9 that has become a mistake. Recent catches the correction at 7.
- At **12** the search terms find a report of clumping at 10. Chimera also recovers the earlier funnel setup at 9 through the reply link.
- At **25** even the right topic is elusive. The question calls it an artificial blizzard jam. The answer at 20 describes a wider chute clearing a blockage. All four miss.

To see why a hit can still mislead, pick a tick from the **Ask** column.

```sh
python -I -B -S laboratory/replay.py --at 9 --variant
```

The variant shows `7+ 2! 1`. Read the liner correction at 7 alongside the old felt advice at 2. Each source picked by a method or named in the answer key appears once, with its reply link when available. Try `--at 25` to see the answer everyone missed. The full log is scored before the display narrows to one question.

Use `--json` for all questions, rankings, reasons and scores. With `--at 9 --json` you get one case with a `sources` list containing each tick, parent and text. [sources.csv](sources.csv) contains the complete history.

### Reference run

These counts come from the supplied 30 sources and 14 questions. **First** counts questions where the wanted source leads. **Hit@3** counts it anywhere in the three slots. **Stale** counts appearances of the tagged obsolete source on the six questions that have one. A hit can also be stale. **Used** counts occupied slots.

| Method | First | Hit@3 | Stale | Used |
| --- | ---: | ---: | ---: | ---: |
| Recent | 3/14 | 9/14 | 0/6 | 42/42 |
| Graph | 2/14 | 6/14 | 4/6 | 33/42 |
| Chimera | 2/14 | 8/14 | 4/6 | 34/42 |
| Both | 2/14 | 8/14 | 4/6 | 34/42 |
| Optional replies first | 9/14 | 11/14 | 5/6 | 35/42 |

## Try a different rule

```sh
python -I -B -S laboratory/replay.py --variant
python -I -B -S -m unittest discover -s laboratory -v
```

The fifth method runs `replies_first` in [replay.py](replay.py) on a separate copy of the same history. It promotes the newest replies to Graph's best match. At **10** that finds a fix despite a distraction about ribbon stock. At **19** three newer tangents push the useful paint result out. At **20** it returns both the correct ledger and the obsolete job token.

In a working copy, change only the return line of `replies_first` to this and rerun both commands. Editing a release file changes its checksum.

```python
    return replies[:5] if replies else list(query.baseline)
```

That drops the original matches whenever replies exist. On this log the variant still hits **11/14**, shows stale advice **2/6** times and uses **28/42** slots. Inspect 9, 16 and 27 to see why. The four reference methods stay fixed. Add `--json` to `--variant` to inspect every choice.

**Open challenge** — Keep at least 11 hits, recover the paint result at 19 and show obsolete advice at most once. Explain which useful source your rule now misses. Try a fresh fictional scene with a later reply that agrees with an older fix, then another where it replaces it. Choose the targets before running your rule. Report misses and occupied slots as well as wins.

Use only the supplied [Query](../docs/RECALL.md#write-a-ranker). Return zero to five distinct visible IDs in a list or tuple. Keep the function stateless and review it locally. Python executes it with your privileges. Never load the key, branch on fixture IDs or phrases, or send text elsewhere.

## How the replay works

1. [Sources](sources.csv) and [questions](questions.csv) use increasing integer ticks. A question runs **before** the source at the same tick. The index receives only earlier text and links to earlier parents. Approvals and visibility are assumed for this fictional history. Questions never enter the index.
2. Recent takes the last three sources, newest first. Graph and Chimera use `Recall.rank` on the same index before it changes. The **Both** method alternates Graph then Chimera, skipping duplicate IDs and continuing if one runs out. Every method may return at most **three distinct sources total**. Empty slots stay empty. This equalises display space. The methods can do different amounts of computation.
3. Only after all predictions does the runner open [targets.csv](targets.csv). Each question has one editorial choice of wanted source and optionally one obsolete source. Neither the answer key nor its explanations go to the rankers. The tests check timing, input visibility, labels, budgets and scoring.

### What the numbers mean

This measures retrieval of a particular earlier source. Seeing it cannot establish understanding or a useful decision. Showing obsolete advice might help explain a correction. The raw rankings precede Spark's card selection and visibility rules. **Both** is an experiment here and differs from the app's Graph + Chimera display.

Several questions follow a change closely, which favours recency. The questions share one small history and some repeat. The key is public and easy to memorise. Treat this as a reproducible way to argue over failures. A claim about general performance needs fresh independent examples.
