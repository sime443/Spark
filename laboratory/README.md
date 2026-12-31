# Retrieval benchmark

Measures top-3 recall and stale recommendations using 30 source records, 14 queries and a fixed time boundary per query.

From the **Spark** directory run this with Python 3.11 or newer. Use `python3` if needed.

```sh
python -I -B -S laboratory/replay.py
```

Inputs are synthetic. The command uses the standard library and Spark's [recall interface](../hive/hiveapp/recall_policy.py). It needs no setup, server, network, model or workspace. Output goes to the terminal.

## Read the evidence

Each row shows a question time, the wanted source, an obsolete source if there is one, and the sources picked in order by each method. A `+` marks a hit and `!` marks obsolete advice. No `+` means a miss. A dash in a method's column means it offered nothing.

Queries 6 and 9 have identical text. At tick 9 the expected source changes from 2 to 7. A result can contain both the correction and the obsolete source.

Inspect a single query with `--at`.

```sh
python -I -B -S laboratory/replay.py --at 9 --variant
```

The variant shows `7+ 2! 1`. It retrieved 7 and also recommended obsolete source 2. Each source picked by a method or named in the answer key appears once, with its reply link when available. Try `--at 25` to see the answer everyone missed. The full log is scored before the display narrows to one question.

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

The fifth method runs `replies_first` in [replay.py](replay.py) on a separate copy of the same history. It promotes the newest replies to Graph's best match. Queries 10, 19 and 20 expose a hit, a miss and a stale recommendation respectively.

In a working copy, change only the return line of `replies_first` to this and rerun both commands. Editing a release file changes its checksum.

```python
    return replies[:5] if replies else list(query.baseline)
```

That drops the original matches whenever replies exist. On this log the variant still hits **11/14**, shows stale advice **2/6** times and uses **28/42** slots. Inspect 9, 16 and 27 to see why. The four reference methods stay fixed. Add `--json` to `--variant` to inspect every choice.

A candidate rule can be compared on hits, stale results and occupied slots. Reserve new histories for evaluation and freeze their targets before tuning.

Use only the supplied [Query](../docs/RECALL.md#write-a-ranker). Return zero to five distinct visible IDs in a list or tuple. Keep the function stateless and review it locally. Python executes it with your privileges. Never load the key, branch on fixture IDs or phrases, or send text elsewhere.

## How the replay works

1. [Sources](sources.csv) and [questions](questions.csv) use increasing integer ticks. A question runs **before** the source at the same tick. The index receives only earlier text and links to earlier parents. Approvals and visibility are assumed for this fixture. Questions never enter the index.
2. Recent takes the last three sources, newest first. Graph and Chimera use `Recall.rank` on the same index before it changes. The **Both** method alternates Graph then Chimera, skipping duplicate IDs and continuing if one runs out. Every method may return at most **three distinct sources total**. Empty slots stay empty. This equalises display space. The methods can do different amounts of computation.
3. Only after all predictions does the runner open [targets.csv](targets.csv). Each question has one editorial choice of wanted source and optionally one obsolete source. Neither the answer key nor its explanations go to the rankers. The tests check timing, input visibility, labels, budgets and scoring.

### What the numbers mean

This measures retrieval of a particular earlier source. Seeing it cannot establish understanding or a useful decision. Showing obsolete advice might help explain a correction. The raw rankings precede Spark's card selection and visibility rules. **Both** is an experiment here and differs from the app's Graph + Chimera display.

Several questions follow a change closely, which favours recency. The questions share one small history and some repeat. The key is public and easy to memorise. A claim about general performance needs fresh independent examples.
