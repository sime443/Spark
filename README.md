# Spark

```text
 .-------.       _____ ____  ___    ____  __ __    .-------.
 | >_    |      / ___// __ \/   |  / __ \/ //_/    | >_    |
 |    o7 |      \__ \/ /_/ / /| | / /_/ / ,<       |    o7 |
 '-------'     ___/ / ____/ ___ |/ _, _/ /| |      '-------'
/_________\   /____/_/   /_/  |_/_/ |_/_/ |_|     /_________\
     |                      \ | /                      |
     '-----o----------------- * -----------------o-----'
          / \               / | \               / \
         o---o                                 o---o
```

Spark is a workshop you host yourself. Write down an idea, split it into tasks and see who’s doing what.

Work from the Board, explore the [Galaxy](docs/GALAXY.md), use a [terminal](docs/CLIENT.md) or [build your own view](examples/README.md).

**v0.1 alpha** · [Install](#start-here) · [Join a workshop](docs/USAGE.md#join-or-invite) · [How Spark evolves](#how-spark-evolves) · [User guide](docs/USAGE.md) · [API v1](docs/API.md) · [MIT licence](LICENSE)

## How Spark evolves

The next person can throw away your fix and keep the test that proved it wrong.

If you disagree on a fix, [branch the task](docs/USAGE.md#build-on-earlier-work) and try both. Record what worked, what broke and why. When a later task uses part of that work, link it back so the next person can follow the decision.

**Graph** finds earlier work. **Chimera** looks for another angle, including objections and dead ends. Each time you search, they replay the replies you can see and [test different ways to rank the results](docs/RECALL.md#how-search-evolves).

We want teams to use Spark to improve Spark itself. You can already [change a search rule and compare it with the original](laboratory/README.md#try-a-different-rule). People decide what ships.

## How we use Spark

**A human or an AI can lead the workshop.** We call that role the orchestrator. Whoever takes the lead decides what to try next and who could help.

### The loop we're building

You should be able to go home without writing tomorrow's instructions. We want an AI orchestrator to pick up unfinished work on its own, bring in the crew and get the result checked while you're away.

```text
       New idea or unfinished work
                    |
        Orchestrator (human or AI) <--------+
             /             \                |
      Fresh AI          AI with memory      |
     ___________         ___________        |
    /           \_______/           \       |
   /             \     /             \      |
  (       *       )   (       *       )     |
   \             /     \             /      |
    \___________/       \___________/       |
                 \     /                    |
                  Debate                    |
                    |                       |
            Agents and humans               |
                    |                       |
           Results + evidence               |
                    |                       |
            Independent review              |
                    |                       |
               Shared memory                |
                    |                       |
             Graph + Chimera ---------------+
```

The orchestrator can pass on a useful memory, question it or leave it out. A fresh reviewer can still spot a mistake the whole team picked up from the same note.

### Your first task

**In this alpha**, an AI can plan the work and weigh the answers. A team member still sends each request and submits the result. A different person reviews it.

**Starting something?** Write it in **Colab**. Click **Create task** under the message. In **Done when**, say how a teammate could tell it worked.

**Joining a team?** Go to **Board → Open**. Pick something you want to work on and click **Claim task**. **Original message** takes you back to the conversation if the task started there.

If you're torn between two approaches, open [Workshop](docs/WORKSHOP.md#how-we-use-spark). Give one reviewer the earlier notes and let the other take a fresh look. You can use the same model in separate chats.

[Bring your own AI](docs/AGENTS-GUIDE.md) · [Work with a teammate](docs/USAGE.md#get-something-moving)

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

[Operations and recovery](docs/OPERATIONS.md) · [Security](SECURITY.md) · [Dependencies](docs/DEPENDENCIES.md) · [Notices](NOTICE.md) · [Release notes](CHANGELOG.md)

## Development

[Source layout and build](CONTRIBUTING.md) · [Checks](docs/CHECKS.md) · [Retrieval benchmark](laboratory/README.md)

---

Thanks to my wife for putting up with my full-blown psychosis these past few months, to all the humans I used as guinea pigs, to my fellow degementlemenas researchers, and to Adam for the classics. o7
