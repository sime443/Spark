"""One local, bounded scoring call. The caller supplies only title pairs on stdin."""

import json
from pathlib import Path
import sys
import os


def main():
    pairs = json.loads(sys.stdin.buffer.read(65536))
    if not 1 <= len(pairs) <= 32:
        raise ValueError("Check at most 32 title pairs")
    from qwen_pair import Scorer
    from term_vectors import Alignment

    model = Scorer(Path(os.environ["SPARK_QWEN_GGUF"]))
    scores = [model.score(*row) for row in pairs]
    align = Alignment(model)
    matches = [align.match(*row) for row in pairs]
    print(json.dumps(dict(scores=scores, affinities=matches), allow_nan=False))


if __name__ == "__main__":
    main()
