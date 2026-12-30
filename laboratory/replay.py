"""Compare Spark's offline recall policies on the fictional theatre log."""
import argparse
import csv
import json
from itertools import zip_longest
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "hive"))
from hiveapp.recall_policy import Query, Ranker, Recall

BUDGET = 3


def replies_first(query: Query) -> list[int]:
    """Example variation. Read replies to Graph's strongest match first."""
    replies = [s.id for s in reversed(query.sources) if s.parent in query.baseline[:1]]
    return list(dict.fromkeys(replies + list(query.baseline)))[:5]


def both(graph, chimera):
    """Alternate, skipping repeats. The first turn goes to Graph."""
    order = (i for pair in zip_longest(graph, chimera) for i in pair if i is not None)
    return tuple(dict.fromkeys(order))[:BUDGET]


def read_rows(name, header):
    rows = {}
    with (HERE / name).open(encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        if next(reader, None) != header:
            raise ValueError(f"{name} needs columns {header}")
        last = 0
        for line in reader:
            if len(line) != len(header) or not line[-1].strip():
                raise ValueError(f"Bad row in {name} on line {reader.line_num}")
            at = int(line[0])
            if at <= last:
                raise ValueError(f"Ticks in {name} must be positive and strictly increasing")
            rows[at] = line[1:]
            last = at
    if not rows:
        raise ValueError(f"{name} is empty")
    return rows


def predict(sources, questions, variant: Ranker | None = None):
    """No answer key here. A question runs before the source at the same tick."""
    index = Recall()
    trial = Recall(graph=variant) if variant is not None else None
    ids, ticks, forecasts = {}, {}, {}
    for at in sorted(sources.keys() | questions.keys()):
        if at in questions:
            question, = questions[at]
            graph = index.rank("graph", question)
            chimera = index.rank("chimera", question)
            orders = {
                "Recent": tuple(reversed(ticks))[:BUDGET],
                "Graph": graph,
                "Chimera": chimera,
                "Both": both(graph, chimera),
            }
            if trial is not None:
                orders["Variant"] = trial.rank("graph", question)
            forecasts[at] = {
                name: [ticks[i] for i in order[:BUDGET]]
                for name, order in orders.items()
            }
        if at in sources:
            ref, text = sources[at]
            parent = None
            if ref:
                if int(ref) not in ids:
                    raise ValueError(f"Source {at} needs a strictly earlier parent")
                parent = ids[int(ref)]
            i = index.add(text, parent)
            ids[at], ticks[i] = i, at
            if trial is not None:
                trial.add(text, parent)
    return forecasts


def evaluate(sources, questions, forecasts, targets):
    if forecasts.keys() != targets.keys() or questions.keys() != targets.keys():
        raise ValueError("Provide exactly one target per question")
    cases = []
    for at, picks in forecasts.items():
        wanted, obsolete, why = targets[at]
        wanted = int(wanted)
        obsolete = int(obsolete) if obsolete else None
        for tick in (wanted, obsolete):
            if tick is not None and (tick not in sources or tick >= at):
                raise ValueError(f"Target at {at} must reference a strictly earlier source")
        if wanted == obsolete:
            raise ValueError(f"Target at {at} cannot also be obsolete")
        cases.append(dict(at=at, question=questions[at][0], wanted=wanted,
                          obsolete=obsolete, why=why, picks=picks))

    scores = {}
    for name in cases[0]["picks"]:
        rows = [(c["picks"][name], c["wanted"], c["obsolete"]) for c in cases]
        scores[name] = dict(
            first=sum(picks[:1] == [wanted] for picks, wanted, _ in rows),
            hit=sum(wanted in picks for picks, wanted, _ in rows),
            stale=sum(old in picks for picks, _, old in rows if old is not None),
            used=sum(len(picks) for picks, _, _ in rows),
        )
    return dict(budget=BUDGET, scores=scores, cases=cases)


def run(variant=None, *, at=None):
    sources = read_rows("sources.csv", ["at", "parent", "text"])
    questions = read_rows("questions.csv", ["at", "question"])
    forecasts = predict(sources, questions, variant)
    targets = read_rows("targets.csv", ["at", "wanted", "obsolete", "why"])
    result = evaluate(sources, questions, forecasts, targets)
    if at is None:
        return result

    # Focus only after scoring. Include missed targets alongside the actual picks.
    case = next((c for c in result["cases"] if c["at"] == at), None)
    if case is None:
        raise ValueError(f"No question at {at}. Choose from {', '.join(map(str, questions))}.")
    ticks = {case["wanted"], case["obsolete"]}
    for picks in case["picks"].values():
        ticks.update(picks)
    evidence = [dict(at=t, parent=int(parent) if parent else None, text=text)
                for t, (parent, text) in sources.items() if t in ticks]
    return dict(case, sources=evidence)


def marked(case, tick):
    suffix = "+" if tick == case["wanted"] else "!" if tick == case["obsolete"] else ""
    return f"{tick}{suffix}"


def pick_text(case, picks):
    return " ".join(marked(case, tick) for tick in picks) or "-"


def show_case(case):
    print(f"Question at {case['at']} | {case['question']}")
    print("Picks are source ticks. + wanted, ! obsolete, - no picks.\n")
    for name, picks in case["picks"].items():
        print(f"{name:<9} {pick_text(case, picks)}")
    print("\nSources picked or named in the answer key")
    for source in case["sources"]:
        reply = f" (reply to {source['parent']})" if source["parent"] else ""
        print(f"{marked(case, source['at']):>4}  {source['text']}{reply}")
    print(f"\nAnswer key | {case['why']}")


def show(result):
    scores, cases = result["scores"], result["cases"]
    count = len(cases)
    changed = sum(c["obsolete"] is not None for c in cases)
    print(f"Theatre log | {count} questions | up to {BUDGET} sources each")
    print("Picks are source ticks. + wanted, ! obsolete, - no picks. No + means a miss.\n")
    print("Ask Want Old  " + "".join(f"{name:<14}" for name in scores).rstrip())
    for c in cases:
        cells = [pick_text(c, picks) for picks in c["picks"].values()]
        print(f"{c['at']:>3} {c['wanted']:>4} {c['obsolete'] or '-':>3}  "
              + "".join(f"{cell:<14}" for cell in cells).rstrip())
    print("\nMethod    First   Hit@3   Stale   Used")
    for name, score in scores.items():
        print(f"{name:<9} {score['first']:>2}/{count:<3}  {score['hit']:>2}/{count:<3}  "
              f"{score['stale']:>2}/{changed:<3}  {score['used']:>2}/{count * BUDGET}")
    print("\nSynthetic retrieval only. A hit can also show obsolete advice.")
    print("Use --json for questions and reasons, --variant to try replies first.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variant", action="store_true", help="add the replies_first rule")
    parser.add_argument("--at", type=int, metavar="TICK", help="inspect one question and its source text")
    parser.add_argument("--json", action="store_true", help="show picks and answer rationales as JSON")
    args = parser.parse_args(argv)
    try:
        result = run(replies_first if args.variant else None, at=args.at)
    except ValueError as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(result, indent=2))
    elif args.at is not None:
        show_case(result)
    else:
        show(result)


if __name__ == "__main__":
    main()
