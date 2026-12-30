"""Build the offline Galaxy tour from the fictional night market. No app, database or server."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "hive/hiveapp/assets"


def read(path):
    return path.read_text(encoding="utf-8")


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Check the offline tour adapter for {old!r}.")
    return text.replace(old, new)


def bundle():
    # These four modules have named exports, no external imports and no conflicting bindings.
    # Refuse new import forms until the tour has been reviewed against the change.
    parts = []
    exports = set()
    for name in ("progress-model", "live-sky", "live-return", "live-galaxy"):
        text = read(ASSETS / (name + ".js"))
        for line in text.splitlines():
            if line.startswith("import "):
                match = re.fullmatch(r"import \{([\w, ]+)\} from '\./([\w-]+)\.js';", line)
                if not match or not all((match[2], n.strip()) in exports for n in match[1].split(",")):
                    raise ValueError(f"Check the offline imports of {name}.")
        exports.update((name, symbol) for symbol in re.findall(
            r"^export (?:async )?(?:function|const) (\w+)", text, re.M))
        parts.append(re.sub(r"^import .*?\n|^export ", "", text, flags=re.M))

    # Substitute a replay for polling and a transient store for browser preferences.
    # The installed workspace keeps its own normal authenticated transport.
    start = parts[-1].index("function liveChanges(")
    end = parts[-1].index("function el(", start)
    parts[-1] = parts[-1][:start] + parts[-1][end:]
    app = "\n".join(parts)
    app = replace_once(app, "cancel = liveChanges({", "cancel = captureTour({")
    app = replace_once(app, "window.localStorage", "tourStore")
    app = replace_once(app, "'/?focus=' + encodeURIComponent(id) + '&view=task'", "'#task-' + id")
    app = app.replace("in this browser", "for this replay")
    app = replace_once(app, "href=\"/\" aria-label=\"Spark workspace\" title=\"Return to the workspace\"",
                       'href="#guide" aria-label="Tour guide" title="Tour guide"')
    app = replace_once(app, "document.title = 'Live Galaxy · Spark';", "")
    if re.search(r"\b(?:fetch|import)\s*\(|^(?:import|export)\s+|\.(?:local|session)Storage", app, re.M):
        raise ValueError("Check browser storage and network use before rebuilding the offline tour.")
    return app


def html():
    fixture = json.loads(read(ROOT / "laboratory/night-market.json"))
    data = json.dumps(fixture, separators=(",", ":"), ensure_ascii=True).replace("<", "\\u003c")
    script = ('(() => {\n"use strict"\nconst market = ' + data + ";\n" +
              bundle() + "\n" + read(ROOT / "tools/tour.mjs") + "\n})();")
    style = read(ASSETS / "live-galaxy.css") + "\n" + read(ROOT / "tools/tour.css")
    if "</script" in script.lower() or "</style" in style.lower():
        raise ValueError("Check the inline tour assets.")
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    return f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-{digest}'; style-src 'unsafe-inline'; connect-src 'none'; base-uri 'none'; form-action 'none'">
<title>Spark · Night market · Offline tour</title>
<style>{style}</style></head>
<body><main id="main"><p>Open this offline tour in a browser with JavaScript and a canvas.
The replay follows a night market crew checking their signs.</p></main>
<dialog id="scene" aria-labelledby="heading"><div>
<button id="close" type="button" aria-label="Close">×</button>
<small id="kicker"></small><h2 id="heading"></h2><section></section>
</div></dialog>
<script>{script}</script>
</body></html>
"""


def write(path):
    path = path.resolve()
    if path.suffix.casefold() != ".html" or path.is_relative_to(ROOT):
        raise ValueError("Choose a new .html file outside the Spark directory.")
    result = html().encode("utf-8")
    with path.open("xb") as file:
        file.write(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="a new .html file outside this directory")
    args = parser.parse_args()
    try:
        write(args.output)
    except (OSError, ValueError) as error:
        sys.exit(f"Tour stopped. {error}")
    print("Open the HTML file in your browser. The replay uses fictional records.")
