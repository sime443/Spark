# Change Memory search

Someone asks how to finish a sign. One reply mentions glare at dusk. Another says that matte paint helped. Searching for *glare at dusk* finds the first reply. Could **Chimera** surface the second, even though it shares none of those words?

Try that change without touching the database. The same Python functions run in **Memory → Graph + Chimera** and the [data API](API.md#local-memory). The planner and the Observer's separate task comparison keep their own rules.

## Compare three searches offline

From the `hive` directory, open Python 3.11 or newer with `python -B -S` or `python3 -B -S`. Paste this example and finish the loop with a blank line. It needs only the standard library.

```python
from hiveapp.recall_policy import Recall
from hiveapp.recall_local import phrase_only, sibling_replies

query = "glare at dusk"
for index in (Recall(), Recall(graph=phrase_only), Recall(chimera=sibling_replies)):
    root = index.add("How should we finish the sign?")
    first = index.add("Check the glare at dusk.", parent=root)
    other = index.add("Matte paint helped.", parent=root)
    last = index.add("Dusk survey postponed.")
    print(index.rank("graph", query), index.rank("chimera", query))
```

The four sources receive temporary IDs 1 through 4 in order. The two tuples are rankings **before** the app builds cards.

| Choice | Graph IDs | Chimera IDs | Other angles shown in the app |
| --- | --- | --- | --- |
| Both built in | `(2, 4)` | `(2, 1, 4)` | The question about the finish |
| Graph requires a whole phrase | `(2,)` | `(2, 1, 4)` | The question, then the postponed survey |
| Chimera picks other replies | `(2, 4)` | `(3,)` | “Matte paint helped.” |

Graph normally finds matching words. Built-in Chimera can draw on earlier reply links, then the app looks for a setback, the conversation around a hit, other word matches and work on the same task. It skips duplicates. Tightening Graph frees up the postponed survey for that last column even though the Chimera ranking stayed the same.

The third search changes the rule itself. [`sibling_replies`](../hive/hiveapp/recall_local.py) finds parents of ranked replies and picks another response to one of them. A shared parent can also lead to an unrelated tangent. Check the original before treating the suggestion as evidence.

## Try it in a fork

1. Use a disposable workspace with made-up text. In **Memory → Notebook**, save and share the four notes above in order without attaching a task. Use **Reply** on the first note for both the second and third notes. Search for `glare at dusk` in **Graph + Chimera**.
2. In [`hive/hiveapp/recall_local.py`](../hive/hiveapp/recall_local.py), change only the last assignment to `CHIMERA: Ranker | None = sibling_replies`. Restart your test copy and repeat the search. Look for the matte paint reply under **Other angles**.
3. For the Graph-only trial, restore `CHIMERA` to `None` and set `GRAPH: Ranker | None = phrase_only`. Restore both to `None` and restart to return to the original behavior. A modified file will differ from its release checksum.

### Write a ranker

Use the [public Python interface](../hive/hiveapp/recall_policy.py). A ranker takes one immutable `Query` and returns a plain list or tuple of **zero to five distinct integer IDs**. An empty answer is intentional. You can ignore the baseline entirely.

| Input | Meaning |
| --- | --- |
| `query.text` | Search text, up to 300 characters in the app and 4,096 in offline replay |
| `query.sources` | A tuple of all authorized `Source(id, text, parent)` rows in insertion order. Each parent is an earlier visible reply target or `None`. |
| `query.baseline` | The built-in top five or fewer for the ranker being replaced |

IDs start at 1 and expire with the index. Spark alone resolves them to source cards, authors, credit and excerpts. It rejects booleans, unknown IDs, duplicates, extra choices and arbitrary text. A failure raises `RankingError` in replay. In the app, the failed ranker reverts to its built-in behavior for that search. The browser names it and the API includes `fallback`. Exception text stays out of the response.

Graph controls up to five direct hits. Explicit references keep priority. Searches consisting only of references such as `note 3` bypass both replacements. A custom Graph returning no hits suppresses the built-in substring search. With no hits the app skips Chimera. A custom Chimera replaces the entire alternative selection, including the built-in preference for setbacks. Spark still removes Graph hits and repeated text, then shows up to three alternatives. Returning `query.baseline` alone skips those built-in contextual suggestions.

## Keep the comparison honest

- **Use reviewed local code.** Rankers execute with the application's privileges. Python provides no sandbox here. Keep them fast and stateless. Never send, log, store or execute search text or source content. Requests cannot select a function or module.
- **Start fresh on each visibility change.** The app [filters the snapshot](../hive/hiveapp/recall.py) before ranking. It includes up to 400 recent visible sources per kind plus up to five explicit references. The searcher's private notes require opt-in. Shared proposals can appear, while private prompts and drafts stay out. Visible text can still contain personal details or unverified claims.
- **Predict before adding a reply.** In replay, supply only approved or synthetic text. `Recall` has no accounts or permissions. Remove clues such as names and explicit IDs from test queries yourself. Call both `rank` methods before `add(reply_text, parent=known_id)`. Both get the same past. Finding a recorded parent measures retrieval of that link. Whether the answer helped takes a separate check.

Run `python -B -S -m unittest hiveapp.test_recall_policy -v` from `hive` for the [offline tests](../hive/hiveapp/test_recall_policy.py). With both settings back at `None`, the [app tests](../hive/hiveapp/test_recall.py) exercise the examples, withdrawal, import credit and error handling through the [test suite](CHECKS.md#automated-checks).
