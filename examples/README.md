# What needs a second look?

This terminal view scans the [v1 task list](../docs/API.md#from-a-message-to-reviewed-work) for tasks in `review`. It sorts by local task ID. Use `show 16` in the [Spark terminal](../docs/CLIENT.md) to inspect task 16 before deciding whether you can review it. The list includes your own submissions. Check the author on the current pending finding. You can only review someone else's work.

## Try the fictional market

From the repository root with Python 3.11 or newer, run the following commands. Use `python3` if needed. No server, packages or account are required.

```sh
python -I -B -S examples/review_queue.py --titles
python -I -B -S -m unittest discover -s tests -p test_review_queue.py -v
```

```text
Night Market (fictional, offline)
Awaiting review: 2 of 3 listed tasks
  #16 "Match a detour to the map"
  #24 "Make a low power preset"
```

Remove `--titles` for IDs and counts only. This example samples three tasks at the start of the [night market tour](../docs/GALAXY.md#offline-tour). To change the demo, edit the rows in `NightMarket.get`. The client reads the same fields from the demo and the real task pages.

## Check an existing installation

In a private interactive terminal, use the trusted origin of an already running Spark. For example, on its host you could run the following command.

```sh
python -I -B -S examples/review_queue.py --origin http://127.0.0.1:4190
```

Verify the printed destination before using the hidden prompts. For another computer use the operator's trusted HTTPS origin. Keep terminal recording off. Titles and IDs can remain in scrollback.

With `--origin`, the [Python client](../docs/CLIENT.md#use-the-python-library) signs in, reads task pages and attempts to sign out. No task, message or read position changes. The server sends complete task rows even when the display hides titles. This example writes no files. If you already have a signed-in client, call `review_queue(client, titles=True)` from the module to get a string. The caller retains the session.

This is one pass through a changing workspace. Overlapping pages, a different workspace ID or version, or a request for a 21st page stop the report. Other changes can still happen between reads. Check the current task before acting.
