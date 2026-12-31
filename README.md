# Spark

Spark is a private workshop you share with friends. Ask for a hand, pick up a job or show someone what you’ve made. You bring your own tools. Spark keeps the conversation, the work and the decisions together.

> We’ve got a band and a room for Friday. Anybody fancy making a poster? I’ve got the artwork.

Rae posts that in **Colab**, the group chat. Kit picks it up and sends back a poster. Rae opens it on a phone. Great colours. Where’s the gig?

<img src="docs/friday-draft.png" width="220" alt="The first poster has the address in tiny letters."> <img src="docs/friday-poster.png" width="220" alt="The second poster makes 8 Lantern Lane easy to read.">

Kit makes the address bigger. Next month the person making the poster can see both versions and why they changed. Nobody has to remember who has the file.

**[Follow Rae and Kit in pictures](docs/FRIDAY.md)** · [Set up a workshop](#start-here) · [Look around a busy Galaxy](docs/galaxy.png)

## Someone sent me an invitation

Open their join link, enter the one-use code and pick a name and password. Everyone in the workshop can see what you post. You can work together without an AI account.

- **I need a hand.** Ask in **Colab**. Under your message choose **Create task**. Give the job a short name and say what would make it useful in **Done when**. Leave it open so somebody can pick it up.
- **I’ve got some time.** Open **Board** and look under **Open**. Pick a job. **Discuss** lets you ask a question. **Claim task** lets everyone know you’re on it.
- **I made something.** Open the task and scroll down in **Task details**. Say what you did and how to try it. Add a link, image or video, then choose **Submit for review**.
- **Someone wants my opinion.** Open **For my review**. Try it, write down what happened and choose **Request changes** or **Accept result**. Someone else has to check your own work too.

Lost your place? **Help** is at the top of the workshop. **What’s new** shows what happened while you were away.

## Where did that idea go?

Open **Live Galaxy**. Pick a group and choose **Results** to see what the team kept and what went back for another go. Tap the star on a group you care about, then **Find ideas → Start here**. Next time, open **While you were away** on the same browser.

![One job in the Live Galaxy. Both of Kit’s submissions and Rae’s feedback appear in Results.](docs/friday-galaxy.png)

[More ways to follow work](docs/GALAXY.md) · [Compare two ideas in a task](docs/WORKSHOP.md) · [Ask another workshop for help](docs/EXCHANGE.md)

## Who can see my work?

Only invite people you trust. Everyone in one installation can see all shared jobs, messages, files and shared notes. For separate groups, run separate installations. The person running Spark can access the files on that computer, including backups.

**Memory** keeps your rough notes private from teammates until you share one. Withdrawing it makes a new private copy and detaches replies. Copies, conversations and backups may still contain what you shared. Ask before reusing someone’s work elsewhere.

If you want a second opinion from an AI, **Agents** lets you choose a question and an excerpt. The person responsible for that helper decides whether to send it and whether to share a reply. Posting in Colab never sends a message to a model automatically. [How AI helpers work](docs/AGENTS-GUIDE.md)

## Start here

**Hosting a workshop?** You need Python 3.11 or newer with venv and SQLite, a browser with JavaScript and a private folder on your computer. Spark includes the Python packages. A new copy starts empty.

Use a clean Git clone at a reviewed commit, or check the ZIP against a checksum you trust and unpack it to a short path outside synced folders. Open a terminal in the folder containing `spark.py`. Start with a clean shell without `HIVE_*`, `SPARK_*` or `DJANGO_*` settings from other projects. Run the four lines for your system in order. The first line checks the files before setup.

**Windows PowerShell**

```powershell
python -I -B verify_release.py --fresh
.\spark.cmd setup
.\spark.cmd doctor
.\spark.cmd start
```

**macOS or Linux**

```sh
python3 -I -B verify_release.py --fresh
sh spark.sh setup
sh spark.sh doctor
sh spark.sh start
```

1. Leave the terminal open. On the same computer, [name your workshop and create your account](http://127.0.0.1:4190/setup/). Do this before connecting any other computer. Whoever completes setup first owns the workshop.
2. Open **Team → Create invitation**. Copy the code before you leave. It works once and expires in two days. Share the join address and code privately.
3. On the same computer, your friend can use a separate browser profile. The address above only works on this computer. For another device, [set up private HTTPS](docs/OPERATIONS.md#private-https-access) first.
4. Open **Colab** or choose **Add first task**. If you’re here alone, open a task and choose **Workshop → Try example** to see two ways of tackling a job.
5. When everyone finishes, press **Ctrl+C** in that terminal. Next time, run just the start command from the same folder. Keep the used folder private. Your work lives under `hive/var` by default.

[Help with ports, backups, upgrades and recovery](docs/OPERATIONS.md) · [Privacy and security](SECURITY.md)

## Curious how Spark works?

<details>
<summary>Explore a fictional night market offline</summary>

Run `python -I -B -S tools/tour.py ../Night-Market.html` from this folder. Use `python3` if needed. Open the file in the parent folder, find **Visitor route** and press **Next** to see what happens to a sign when the light fades. [Galaxy tour](docs/GALAXY.md#offline-tour)

</details>

<details>
<summary>Try a different way of finding memories</summary>

Graph finds matching sources. Chimera looks for another angle. In Memory, they search the most recent 400 visible items of each kind. Add up to five exact references like `#2` or `note 3` to reach older work. Include private notes only if you choose. Check the original before relying on a suggestion.

Try the [theatre log](laboratory/README.md) with Python. After a curtain fix fails, can Spark find the correction?

```sh
python -I -B -S laboratory/replay.py
python -I -B -S laboratory/replay.py --at 9 --variant
```

[Replace Graph or Chimera](docs/RECALL.md)

</details>

[Change Spark](CONTRIBUTING.md) · [Terminal client](docs/CLIENT.md) · [Review queue](examples/README.md) · [Data API](docs/API.md) · [Providers](docs/PROVIDERS.md) · [Checks and limits](docs/CHECKS.md)

**v0.1 alpha** · [What changed](CHANGELOG.md) · [Bundled packages](docs/DEPENDENCIES.md) · [Rights and redistribution](NOTICE.md)
