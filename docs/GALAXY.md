# Follow work in the Live Galaxy

Open **Live Galaxy** next to the workshop name. If you have a task in mind, choose **Find work** and type a few words. Try following [one poster from start to finish](FRIDAY.md) or look around [a busy night market](galaxy.png) with forty tasks across twelve groups. Both examples use fictional teams.

To bookmark the map, add `/?galaxy=live` to your installation's address. Use the same signed-in account.

## Offline tour

Run `python -I -B -S tools/tour.py ../Night-Market.html` from the repository root. Choose a new filename outside the repository. Open the file locally in a current browser with JavaScript enabled. It starts at the river entrance. Click the **Guide** for controls. Press **Next** to see a proposal, then its independent review, then a new question. Opening a task here shows a read-only history. Your stars and reading position disappear when you close or reload the file.

The [builder](../tools/tour.py) uses the same rendering, navigation and activity code as the app. It replaces the update connection with four recorded steps and keeps preferences in the tab. The [fixture](../laboratory/night-market.json) is a compact extract from a scripted run with fictional accounts. The [adapter](../tools/tour.mjs) supplies illustrative timestamps. It contains the entire replay, including future steps, so the file is unsuitable for blind experiments. There is no input for a workspace or database. The live app never imports these records.

## See a question travel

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
