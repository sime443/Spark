# Memory retrieval

**Graph** ranks matching sources. **Chimera** adds candidates from related records and explicit replies. The browser’s **Memory → Graph + Chimera** and the [data API](API.md#local-memory) use the same Python policy. The planner and Observer have separate policies.

## How search evolves

When you hit **Reply**, you leave a useful clue. Spark knows which earlier message you were answering. Can it find that message again from your words alone?

On each search, Spark rebuilds an index from the records you can see. It replays them in order. For each linked reply to an earlier visible message or shared note, Graph and Chimera rank the older records before Spark reveals the reply link. A mention, a like or an assignment doesn’t count as a reply.

Each tool tries six sets of weights. One might favor rare words, another recent messages. After eight replies, Spark keeps the current leader unless the best challenger beats it on at least two replies and gains at least half a point overall. Finding the source first earns one point, second earns half, down to a fifth for fifth place. A miss earns zero.

Two new variations replace the two lowest-ranked challengers. Each mixes the leader’s weights with another survivor’s and changes one weight. The next eight replies put them to the test.

The shared history persists. The weights live for one search. Two teams running the same code can get different results because their histories differ. Finding the right message tells you who replied to what. You still have to check whether the advice worked.

[How Spark selects records](../hive/hiveapp/recall.py) · [Selection and mutation](../hive/hiveapp/recall_engine.py) · [Compare rules offline](../laboratory/README.md#try-a-different-rule)

## Compare three searches offline

Run with `python -B -S` from `hive/`. No database or model is required.

```python
from hiveapp.recall_policy import Recall
from hiveapp.recall_local import phrase_only, sibling_replies

query = "stale cache"
for index in (Recall(), Recall(graph=phrase_only), Recall(chimera=sibling_replies)):
    root = index.add("Investigate duplicate records.")
    first = index.add("Found a stale cache.", parent=root)
    other = index.add("Invalidate after each write.", parent=root)
    last = index.add("Cache size increased.")
    print(index.rank("graph", query), index.rank("chimera", query))
```

IDs follow insertion order. Raw rankings precede deduplication in the interface.

| Override | Graph IDs | Chimera IDs |
| --- | --- | --- |
| None | `(2, 4)` | `(2, 1, 4)` |
| `graph=phrase_only` | `(2,)` | `(2, 1, 4)` |
| `chimera=sibling_replies` | `(2, 4)` | `(3,)` |

The phrase filter drops ID 4. The sibling rule recovers ID 3 through the common parent of IDs 2 and 3. Shared parentage alone does not establish relevance.

## Try it in a fork

1. Save the four records as shared notes in an isolated workspace. Use **Reply** on the first note for records 2 and 3. Leave records 1 and 4 unlinked. Search for `stale cache`.
2. In [recall_local.py](../hive/hiveapp/recall_local.py), set `CHIMERA: Ranker | None = sibling_replies`. Restart the development copy. Repeat the search and inspect **Other angles**.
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
