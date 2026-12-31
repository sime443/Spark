# Live Galaxy

Open **Live Galaxy** beside the workshop name. The direct route is `/?galaxy=live` on your Spark host. It requires a signed-in session. Board and Galaxy read the same tasks.

## Offline tour

```sh
python -I -B -S tools/tour.py ../Galaxy.html
```

Run from the repository root with a new output path outside it. Open the HTML file locally with JavaScript enabled. **Next** advances a recorded event. Open a task to inspect its history. Follows and reading positions reset on reload.

The [builder](../tools/tour.py) uses the application renderer and replaces polling with a four-step [fixture](../laboratory/night-market.json). The [adapter](../tools/tour.mjs) supplies display timestamps. The file embeds all four steps, including future events. Keep it out of blind evaluations. It reads no workspace data.

## Follow a task

1. In Colab, ask a question and turn it into a task. Team members can see it. A saved personal note stays private until you choose to share it.
2. Open **Live Galaxy**. Use **Find work** and type a few words, a contributor or a task number such as `#14`. A group includes the original task, its smaller tasks and its branches. A link to an earlier result can join two groups without combining their histories.
3. Choose the group. The ring shows how its work is divided among the stages in the legend. The activity panel names each stage in text. Select a contributor or an open task to narrow the history. **Open task** takes you to the workspace to join the conversation, take the task or open a workshop.
4. Switch to **Results** for the evidence and the reviewer's decision. **Across Spark** shows recent activity from different groups. **Follow latest** takes you back to new work as it arrives.
5. The view checks periodically for changes while the page is visible. A new activity marks the area where it happened. A private workshop note does not create shared activity. The submission and review do.

## Come back tomorrow

Click the ☆ on an idea, including a teammate's idea, to follow it. Open **Find ideas** and choose **Start here**. This saves a reading position. A direct link to the panel is `/?galaxy=live&ideas=1`.

After updates, choose **While you were away**. Filter to followed or changed ideas, open a result or expand a list of updates. **Mark all seen** covers all groups in the current review, including groups hidden by a filter. The review holds the version it opened on. Newer work stays unread until you include it or open a new review. Merely looking leaves the reading position unchanged.

This browser saves task numbers and a reading position separately for each installation, account and goal. The list is local to this browser profile. Clearing site storage or restoring a backup with a new signing key can reset it. If storage is unavailable, follows last only for this tab. The workspace's separate **What's new** control retains its own position. Older entries can have less detail. Open the source task for full evidence.

## Move around

- Drag to rotate. Use the wheel or the zoom buttons to move closer. The focus button zooms to selected work. Reset returns to the overview.
- Focus the canvas and use arrow keys to rotate, `+` or `-` to zoom and `Home` to reset.
- **Find work**, **Find ideas**, the activity list and **Board** also work without picking a dot. The [data API](API.md) is available for other clients.
- The workspace's task map puts individual tasks next to editing controls. The Live Galaxy groups those same records for watching and returning.
