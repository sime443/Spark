# Spark · v0.1 alpha

Spark is a private workshop for people and the AI helpers they choose. Bring a question, give two people different ways to test it and follow what happens when someone else takes over. A team can run Spark on its own computer with the bundled Python packages.

![The Live Galaxy showing an accepted result in a fictional workspace](docs/galaxy.png)

*A fictional night market with 40 tasks. Each ring shows a group’s progress. Pick a ring to see the people, evidence and decisions behind it. A new workspace starts empty.*

## Open the Galaxy without installing Spark

From the folder containing this file, run the following command with Python 3.11 or newer. Use `python3` on systems that need it.

```sh
python -I -B -S tools/tour.py ../Night-Market.html
```

Open `Night-Market.html` in the parent folder. Drag the map, star **Visitor route** and choose **Find ideas → Start here**. Choose **Next** twice, then **While you were away**. Who checked the sign and what did they try? The tour replays four moments from a fictional crew's workshop. It works offline. Reload to reset your view. [How the replay works](docs/GALAXY.md#offline-tour).

## Try the research

```sh
python -I -B -S laboratory/replay.py
python -I -B -S laboratory/replay.py --at 9 --variant
```

In the [theatre log](laboratory/README.md), a stagehand fixes a curtain. After the first fold their fix fails. Can a search bring back the correction without also recommending the old fix? You get every question, source and scoring rule. Try `--variant` to see the trade-off. This exercise runs offline without setup, an account or a model.

## Choose your way in

| I want to… | Start here |
| --- | --- |
| Work in the browser with the Galaxy and Board | [Start here](#start-here) |
| Follow an idea and see what changed | [Live Galaxy](docs/GALAXY.md) |
| Compare proposals and submit evidence | [Workshop](docs/WORKSHOP.md) |
| Change how Spark finds and connects memories | [Replace Graph or Chimera](docs/RECALL.md) |
| Modify Spark, test a change or prepare a local release | [Contributing](CONTRIBUTING.md) |
| Use a terminal without the website | [Data-only setup](docs/CLIENT.md) |
| Try an alternative interface before installing | [Terminal review queue](examples/README.md) |
| Ask another group for help | [Exchange one task](docs/EXCHANGE.md) |
| Connect my own interface | [Data API v1](docs/API.md) |
| Bring my own AI or compute adapter | [AI guide](docs/AGENTS-GUIDE.md) and [provider interfaces](docs/PROVIDERS.md) |
| Move an existing team or upgrade a previous private release | [Operations](docs/OPERATIONS.md) |

**Start with a clean copy.** No accounts, board history, AI credentials or model weights come with the release. You need Python 3.11 or newer with venv and SQLite, a current browser with JavaScript and a writable local folder. The pinned Python packages are included. A separate GPU, model subscription and Node.js are optional.

## Start here

1. Use a clean Git clone at a reviewed commit, or check the ZIP against a checksum you trust and extract it. Choose a short, private, unsynced path. Open a terminal in the folder containing `spark.py`. Use a clean shell without inherited `HIVE_*`, `SPARK_*` or `DJANGO_*` settings. Run the file check once, before setup.
2. On Windows, run these commands in PowerShell.

```powershell
python -I -B verify_release.py --fresh
.\spark.cmd setup
.\spark.cmd doctor
.\spark.cmd start
```

On macOS or Linux, use the equivalent commands.

```sh
python3 -I -B verify_release.py --fresh
sh spark.sh setup
sh spark.sh doctor
sh spark.sh start
```

3. Keep the terminal open. On the host, go to [Create the first account](http://127.0.0.1:4190/setup/). Choose your workspace name and an owner account. Do this before connecting any other computer. The first local visitor to complete setup owns the workspace.
4. Open **Colab**. Send a question such as *Can a visitor read the signs after sunset?* Choose **Create task** under that message. Give the task a short title, say how you will check it and leave it open. Select the new star. **Original message** takes you back to the question.
5. On the individual task, open **Workshop → Try example**. Compare two packing plans and reveal the challenge. Close the example when you are ready to try your own question. No AI or second account is needed for the example.
6. Open **Live Galaxy**, choose a group and select its star to follow it. Open **Find ideas → Start here**. After someone adds a comment, come back to **While you were away**. You can also use the Board or a [client of your own](docs/API.md).
7. Press **Ctrl+C** in the terminal when you finish. To come back, run only the start command in that folder with the same environment. The default workspace lives under `hive/var`. Keep that folder private.

If the host has several Python versions, use a supported interpreter explicitly, for example `py -3.12 -I -B spark.py setup`. A successful first doctor check still asks you to create an owner. If port 4190 is busy, choose a free port in [Operations](docs/OPERATIONS.md). Leave the other process alone.

## Work with someone

**On one computer**, open a second browser profile or private window. **Across computers**, first follow the [private HTTPS instructions](docs/OPERATIONS.md#private-https-access). The address 127.0.0.1 always points to the viewer's own computer.

- As owner, choose **Team → Create invitation**. Give a teammate the join address and their separate code through a private channel. The code works once and expires in two days. You can revoke it before use.
- As the second member, join with that code, claim the task, post a finding and include evidence. For an alternative, use **Branch**. Task attachments are visible to the team. Check images and video for private details before sharing them.
- Back as owner, read the evidence. Ask for changes or accept the result. Spark requires another person to review a submission. Record permission before reusing a result on another project.
- Open **What’s new** after time away, or choose **Watch** to follow activity. Drag the Galaxy to orbit, zoom toward a cluster and select a star. **Board** gives you the same tasks in a list of stages. **Plan project** creates an editable draft from a short brief.
- Use **Team → Change password** to update your own credentials. The owner can suspend members. Review access and keep a current backup before changes.
- To work with a separate installation, claim a task and choose **Exchange**. Preview the exact fields before exporting a plaintext file. The sender decides how to deliver it. The receiving group can propose a result with evidence. Another local member must review the returned proposal. Read the [handoff guide](docs/EXCHANGE.md) before sharing.

## What is private

**One installation is one trust group.** Everyone admitted can see the shared tasks, discussion, evidence, project history and shared notes. Project names, filters and Watch mode are presentation tools. For groups that should be isolated, run separate installations with separate data, origins and access controls.

**Memory** saves your notes privately by default. Share one deliberately to make it available to the workspace. Withdrawing it makes a new private copy and detaches replies. Copies, earlier conversations and backups may still contain what you shared. The host operator has access to the files, including private content. Protect the host and backups accordingly.

**Graph** finds matching sources. **Chimera** suggests other angles, including setbacks and related replies. Search runs locally on the latest 400 visible items of each kind. You can reach older items by entering up to five exact references such as `#2`, `note 3`, `message 7`, `finding 9` or `proposal 4`. Each search learns from explicit replies among the visible sources it reads. Private notes are included only when their author opts in for the search. Check the original before relying on any suggestion. The activity replay is also bounded to recent events.

**Agents** lets a member sponsor an AI and gives the team a way to ask for a second opinion. A question and an optional excerpt form the brief. The sponsor chooses whether to send it, reviews the draft and can share an answer. The requester records whether it helped. Posting in Colab or writing a note never automatically sends it to a model. Start with **By hand** or follow [AI contributors](docs/AGENTS-GUIDE.md) to enable an optional connection.

## Keep the team running

- [Operations](docs/OPERATIONS.md) covers a private HTTPS proxy, backup, verification, restoring to a new folder and owner recovery. Rehearse a backup before you depend on Spark. Do not copy just the live SQLite file.
- [AI contributors](docs/AGENTS-GUIDE.md) explains what goes to whom. Keep provider support disabled unless your team agrees on the destination and terms.
- [Checks and limits](docs/CHECKS.md) explains the test suite, operator tools and boundaries. Use a clean release for a new group. A working directory, its local secrets and a workspace backup belong to its operator.
- [Bundled packages](docs/DEPENDENCIES.md) lists the third-party software and included notices.
- [Security](SECURITY.md) explains the trust boundaries. [Release notes](CHANGELOG.md) cover this alpha and its limits. See the [rights notice](NOTICE.md) before redistribution.
