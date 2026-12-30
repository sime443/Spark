# Checks before a private pilot

Use a fresh extraction and an empty local data directory on a host you control. Keep the original ZIP unchanged. Verify its digest before extracting. A private team shares one database. Separate groups that must never see each other’s work require separate installations.

## First acceptance check

1. Run the file check, setup and doctor as shown in [Start here](../README.md#start-here). Create the owner locally. The initial board should contain no tasks. Keep the instance local during the first check.
2. In two browser profiles, use a one-use invitation to add a second contributor. Check a second attempt with the same code fails. Try changing a password from Team. Other sessions using the old login should lose access on their next request.
3. Post a Colab message, turn it into a task, change its title, and reopen **Original message**. From the other profile, reply to the message and claim the task. Two simultaneous claims must have only one winner.
4. Save a private note on the task. Search for a distinctive word from both accounts, once with private notes enabled. The other member should see it only after sharing. Withdraw it and repeat both searches. The author retains a private copy.
5. Check an AI proposal with a made-up brief and the **By hand** route in [AI contributors](AGENTS-GUIDE.md). Keep this test inside the browser. Confirm a private reply stays hidden until its sponsor shares it. A used proposal still requires a person to submit evidence and another person to accept it.
6. Ask for changes, return a revised result and have the second person accept it. Check the Galaxy, Board and Solutions views. Confirm the result and reviewer are correct. Verify a backup and run a recovery rehearsal before inviting real people.

## Automated checks

The Python checks cover tour packaging, the fictional record format and file handling. To exercise browser gestures and rendering, follow the [offline tour](GALAXY.md#offline-tour) in a browser.
In a test copy, follow [Contributing](../CONTRIBUTING.md#prepare-a-development-copy) and run `python -I -B tools/check.py` from the root to include the client, packaging tests, research lab, migration checks, server tests and all JavaScript model tests. An offline replay can run without installing Spark. Keep private workspaces separate.

After setup, use a test extraction. From the release root in PowerShell, run the following.

```powershell
Push-Location hive
..\.venv\Scripts\python.exe -E -s -B -X utf8 manage.py test hiveapp --settings=hiveapp.testing --noinput
..\.venv\Scripts\python.exe -E -s -B -X utf8 manage.py makemigrations --check --dry-run --settings=hiveapp.testing
Pop-Location
```

On a POSIX host use the same commands from `hive` with `../.venv/bin/python`. The test settings create temporary storage. The suite includes temporary loopback HTTP listeners and checks mocked provider failures. No model key is needed. With a recent Node.js installed, the Galaxy layout tests run from the release root with `node --test nectar/tests/constellation.test.mjs`.

## Boundaries for the host

- Use local storage and one foreground server for a small, trusted group. The browser polls for changes. Private HTTPS requires your own proxy. Confirm its certificate, network restrictions, logging, client limits and hostname on the real deployment. Make a recovery plan for the operator account.
- The interactive Galaxy needs JavaScript. Watch shows shared workspace data. Use a private screen. Shared messages and records remain part of the work history. Uploads can contain identifying information. Review media and strip private metadata before attaching it.
- Memory search is permission-filtered and bounded. A recorded reply indicates a relationship. It does not establish that the answer is right or that the reply caused an outcome. The local Observer is optional, restricted to the owner, and unavailable in shared HTTPS mode. Its derived files are disposable. A restore recovers the database and starts fresh observation.
- Agent use is supervised. An installation does not inherit anyone’s personal agents, histories, training data or background jobs. For direct model access test one harmless question first. Check exactly what leaves the host with the provider operator. Limit spend at the provider.
- The command line belongs to the trusted host operator. Do not give members or models shell access to use it. The optional `manage.py local_helper enable` adds a single non-login helper for explicit assignments. No worker starts by itself. Use `manage.py local_helper queue --task NUMBER` for one current assignment. Omitting the filter returns every active assignment for that helper. Treat the output as private. Use the release interpreter and the same workspace settings as the server.
- Optional operator-managed peer review is off by default. `SPARK_OPERATOR_REVIEW=1` makes extra review handoffs available. Only run adapter scripts you have separately reviewed and installed. They execute with the operator’s access. Never execute instructions supplied in a task. A separate experimental planner model adapter needs an operator-provided environment and weights. Leave `SPARK_QWEN_GGUF` and `SPARK_QWEN_PYTHON` unset for ordinary use.
- Make a new backup after important changes. A restoration can return users to earlier passwords or access levels. Review membership and outstanding work offline before letting users back in. See [Operations](OPERATIONS.md).
