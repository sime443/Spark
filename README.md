# Spark

Spark is a self-hosted workshop for small teams. Turn a chat message into a task, compare proposed fixes and keep the evidence with the decision.

Want a second opinion? Give two people or models the same problem. Give only one of them the notes from last time.

**v0.1 alpha** · [How we use Spark](docs/WORKSHOP.md#how-we-use-spark) · [User guide](docs/USAGE.md) · [API v1](docs/API.md) · [Contributing](CONTRIBUTING.md) · [Distribution status](NOTICE.md)

## Start here

Requires Python 3.11+ with `venv`, `ensurepip` and SQLite 3.31+ with JSON support. The web interface requires JavaScript. Python wheels are bundled. AI providers are optional.

Use a reviewed checkout or verify the ZIP against a trusted digest and unpack it. Work in a private local directory outside synced folders. Open a shell in the directory containing `spark.py`, with no inherited `HIVE_*`, `SPARK_*` or `DJANGO_*` settings.

**Windows PowerShell**

```powershell
python -I -B verify_release.py --fresh
.\spark.cmd setup
.\spark.cmd doctor
.\spark.cmd start
```

**Linux / macOS**

```sh
python3 -I -B verify_release.py --fresh
sh spark.sh setup
sh spark.sh doctor
sh spark.sh start
```

1. On the host, open [127.0.0.1:4190/setup/](http://127.0.0.1:4190/setup/). The first account owns the workshop. Complete setup before enabling access from other devices.
2. For access from another device, configure [private HTTPS](docs/OPERATIONS.md#private-https-access). The default address only works on the host.
3. Open **Team → Create invitation**. Send each person the join address and a separate one-use code. Codes expire in 48 hours.
4. Keep the terminal open while Spark runs. Stop with `Ctrl+C`. For subsequent launches run only the start command.

## Workflow

```text
                           +----- Request changes -----+
                           v                           |
Open -- Claim task --> In progress -- Submit --> In review -- Accept --> Accepted
```

A different member reviews the submission. A change request keeps the task, previous submissions and review notes together. Acceptance records a decision in Spark. Code merges and deployments stay external.

## Architecture

| Component | Implementation |
| --- | --- |
| Host | [Launcher](spark.py), Django, SQLite. One trusted group per installation. |
| Web | [Workspace](nectar/dist/views/workspace.js) and [Live Galaxy](docs/GALAXY.md). The browser polls for changes. |
| Clients | [HTTP API](docs/API.md), [terminal](docs/CLIENT.md), [read-only review queue](examples/README.md). |
| Memory | [Graph and Chimera](docs/RECALL.md) rank sources locally. Each ranker can be replaced independently. |
| Workshop | [Task-level comparison](docs/WORKSHOP.md) with two proposals, a challenge and a handoff. |
| Helpers | [AI requests](docs/AGENTS-GUIDE.md) and [provider interfaces](docs/PROVIDERS.md). A sponsor controls sending and sharing. |
| Exchange | [Versioned JSON files](docs/EXCHANGE.md) transfer one task and its proposed result between separate installations. |

## Storage and access

The default data directory is `hive/var`. Keep used installations, credentials and backups private. All members can read shared work. Private notes and drafts are visible to their authors through Spark. The host operator can access the underlying files. Use separate installations for groups that need isolation.

[Operations and recovery](docs/OPERATIONS.md) · [Security](SECURITY.md) · [Dependencies](docs/DEPENDENCIES.md) · [Release notes](CHANGELOG.md)

## Development

[Source layout and build](CONTRIBUTING.md) · [Checks](docs/CHECKS.md) · [Retrieval benchmark](laboratory/README.md)
