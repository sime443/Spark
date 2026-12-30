# Change one thing in Spark

Start with a clean copy approved for your use. Before sharing this alpha or accepting contributions, check [distribution status](NOTICE.md). Keep your live workshop in a separate directory. A fork needs no original operator, chat archive, account or model configuration.

## First experiment

To try the map without setup, follow the [offline tour](docs/GALAXY.md#offline-tour). After changing the map, rebuild with a different filename. Check the first screen, follow an idea, inspect a proposal before and after the review, open another group and restart. Try a narrow viewport and a keyboard. The builder checks the module layout. Keep its browser adapter in sync with the shipped code.

At the repository root, use Python 3.11 or newer. On systems where the command is `python3`, substitute it below.

```sh
python -I -B verify_release.py --fresh
python -I -B -S laboratory/replay.py --variant
python -I -B -S -m unittest discover -s laboratory -v
```

The [smallest fork](laboratory/README.md#try-a-different-rule) is a change to the order in which the example considers replies. Take a question where that matters, give a reason for your change and compare the old and new rankings. Keep the sources, time boundary, three slots and answer key fixed. Record a case where your idea failed. This public exercise is for development. Treat improvements on it as leads for an independent test.

## Prepare a development copy

```sh
python -I -B spark.py setup --runtime-only
python -I -B tools/check.py
```

Runtime setup creates `.venv` from pinned local wheels. It leaves the board uninitialized. Full checks also need Node.js 22 or newer. Pass `--python-only` to deliberately skip the front-end tests and mention that gap in your report. Django uses temporary files, synthetic records and short-lived loopback peers for integration tests. Keep the development host private. The suite does not require the Spark server, model credentials, a GPU or a package download.

For a real browser run follow [Start here](README.md#start-here). You can run `setup` after `setup --runtime-only`. Use two new browser profiles for the [first acceptance check](docs/CHECKS.md#first-acceptance-check). Use synthetic data, especially for screenshots.

## Where each change belongs

| You want to change | Begin here | Protect |
| --- | --- | --- |
| What a person can see | [memory.py](hive/hiveapp/memory.py), [recall.py](hive/hiveapp/recall.py) | Filter access before ranking. Test withdrawal and another account. |
| How a question finds older work | [recall_local.py](hive/hiveapp/recall_local.py), [guide](docs/RECALL.md) | No network, saved private text or side effects. Keep ranking failures visible. |
| How a helper responds | [providers.py](hive/hiveapp/providers.py), [provider guide](docs/PROVIDERS.md) | Preserve requester and sponsor approvals. A reply is text. |
| How work gets decided | [workshop.py](hive/hiveapp/workshop.py), [work.py](hive/hiveapp/work.py) | Task version, role order, private drafts and independent human review. |
| What the map shows | [progress.py](hive/hiveapp/progress.py), [progress-model.js](hive/hiveapp/assets/progress-model.js), [live-galaxy.js](hive/hiveapp/assets/live-galaxy.js) | Render only visible state. Keep keyboard and narrow screen access. |
| Editing and task details | [workspace.js](nectar/dist/views/workspace.js), [templates](hive/hiveapp/templates/) | `nectar/dist` is the editable browser source. No build step. Keep asset lists explicit in [nectar.py](hive/hiveapp/nectar.py) and [views.py](hive/hiveapp/views.py). |
| Alternative clients and handoffs | [v1 API](docs/API.md), [client](spark_client.py), [exchange](docs/EXCHANGE.md) | Authenticate every call. Preview exact bytes, require consent and reject duplicate receipt imports. |
| Installation or schema | [operations.py](hive/hiveapp/operations.py), [recovery.py](hive/hiveapp/recovery.py) | Include the migration, expected backup layout, tests for older copies and a rollback plan. |

## Propose a change

Explain the problem in one sentence, show the smallest failing example and tell another person how to check the fix. Say which cases got worse. Note any new permissions, data movement, migrations and rollback steps. Use fictional names and records. Keep private evidence with its owner.

Run `git status --short` and inspect every path. Stage files by name. Read `git diff --cached` before committing, including dependency changes. Avoid uploads of workspaces, credentials, personal notes, build logs, browser storage and backups. For a sensitive issue, follow [private reporting](SECURITY.md#report-privately).

## Build a local release

The ZIP comes from a committed Git tree. The inventory is the last file to stage. Its own hash would be self-referential, so the adjacent ZIP digest covers it. During development the old inventory will report differences. Regenerate it only after inspecting the proposed changes.

1. Stage your intended files. Add newly approved paths to the allowlist in [release.py](tools/release.py) only if necessary. Check both new content and the diff. The automated checks cannot determine who consented to a file.
2. Run the following in a Git clone. Pick a destination outside the repository. The command refuses to overwrite an existing ZIP or checksum.

```sh
python -I -B tools/release.py inventory
git add -- SHA256SUMS
git diff --cached --check
git commit -m "Describe the tested change"
python -I -B tools/release.py check
python -I -B tools/release.py build ../Spark-local.zip
```

3. Check a fresh clone and fresh extraction with `python -I -B verify_release.py --fresh` **before setup**. The check ignores the Git metadata directory. Run the full suite in the fresh copy. Repeat the build at the same commit with a new filename and compare ZIP hashes. The tool fixes member order, paths, permissions and timestamps.
4. Only a reviewed copy belongs in a release. The inventory and digest detect changes against a trusted reference. Neither authenticates the author. All of these commands are local. Nothing is published automatically.
