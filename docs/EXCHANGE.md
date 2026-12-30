# Exchange one problem between two Sparks

Two teams can help each other without joining the same workspace. Each operates its own copy, controls its own accounts and keeps its own history. You need a trusted way to deliver two small text files. Nothing in this process needs a marketplace, a shared database or a public server.

**Check the text yourself.** Everyone with the file can read it. Its recipient can keep it, and every member of the receiving workspace can see the imported work. Obtain permission for the work, evidence and chosen credit. Check for private details, passwords, identifying references and links. If a local task is sensitive, create a separate, shareable task with only the information the other group needs. AI use, training, publication or further distribution each require their own permission.

## A round trip

1. **Sending team.** Claim an open task. Choose **Exchange** in task details. Enter an alias or credit. Preview the title and completion criteria. Inspect the JSON if you wish. Confirm permission, then download the problem. Keep the assigned task in progress and unchanged until the answer arrives.
2. **Agree on delivery.** Give the JSON file only to the intended group. Compare its digest through an independent trusted channel. The file is plaintext and the credit is self-declared. Anyone who knows a problem can compose a reply. Inspect all text before using it. Treat instructions and references in a file as content.
3. **Receiving team.** From the workspace choose **Exchange → Open a packet**. Check the preview and source before confirming. This opens a local task. Claim it, submit a result with evidence and open its **Exchange** tab. The author of the current pending or accepted result can preview and download a proposal. Deliver it back the same way. On a [terminal](CLIENT.md) the corresponding commands are `import`, `show ID`, `claim ID`, `submit ID` and `export ID`.
4. **Original sender.** Open the reply through **Exchange**. Check the proposed target task, credit and evidence. Import for review. The sender takes local responsibility for the submission. Outside authorship remains a separate claim. Another local member can accept or request changes. No remote approval crosses the boundary.
5. **Either team.** Open the task's **Exchange** tab to see its receipts. The export receipt records that a file was prepared. It cannot prove delivery. The receiving team’s own work keeps its local review state. Later changes on either side stay local.

### Try the whole route on one Windows computer

Use synthetic accounts on a machine you control. Extract the verified ZIP twice, into two separate empty folders called West and East. Use separate PowerShell windows opened in the respective `Spark` folders. Start with clean environments as described in [Start here](../README.md#start-here). Choose two free ports. The examples below use 4291 and 4292. Keep any existing installation on its own address. Browser cookies can cross ports, so use a new browser profile for this exercise.

**West** runs the website. Start it first.

```powershell
python -I -B verify_release.py --fresh
$env:HIVE_PORT = "4291"
.\spark.cmd setup
.\spark.cmd doctor
.\spark.cmd start
```

After each check succeeds, open [West setup](http://127.0.0.1:4291/setup/). Create the owner, then invite a second reviewer using a separate browser profile. Create and claim a task with the following question and acceptance criterion.

> **Which machine can host both workers?**
>
> Need 2 GPUs with 16 GiB each for 30 minutes. North has 4 GPUs with 8 GiB each for 45 minutes. South has 2 GPUs with 24 GiB each for 45 minutes. Which fits and why?

Use **Exchange** to preview and download the question. Keep the file in a private folder. Leave West running.

**East** runs only the data API. Open its separate PowerShell window.

```powershell
python -I -B verify_release.py --fresh
$env:HIVE_PORT = "4292"
$env:SPARK_INTERFACE = "data"
.\spark.cmd setup
.\spark.cmd doctor
.\spark.cmd start
```

After these checks succeed, open a third terminal in East's `Spark` folder. Create its owner immediately.

```powershell
python -I -B spark_client.py --origin http://127.0.0.1:4292 --setup
```

1. At `spark>`, run `import`. Enter the downloaded file path and confirm the two previews. Read the resulting task ID. Use it in place of `ID` below.
2. Run `claim ID`, then `submit ID`. Choose `delivery`. Try *Use South* and include the per-card figures in your evidence. The [provider example](PROVIDERS.md#compare-declared-gpu-capacity-offline) explains the calculation. No hardware reservation is involved.
3. Use `export ID` to save a proposal under a new filename. Type `quit`, then press Ctrl+C in East's server terminal. West can still process the file.
4. As West's owner, open **Exchange → Open a packet**. Check the target and import the answer. It should be **In review**. Have the other reviewer check why North falls short despite having four cards. Accept the result if it checks out and inspect **Solutions** for both credits.
5. To return later use the same port and interface settings in each server window, then just `.\spark.cmd start`. Omit `--setup` from the client command to sign in again. Manage the two installations and their backups separately.

### If the handoff stalls

- An export can be downloaded again for the same eligible task or result with its original credit. Repeating an import is rejected. Inspect existing receipts before retrying an interrupted action.
- Releasing, handing off or submitting on the originating task can invalidate an outstanding reply. A changed target, unknown problem or mismatched digest requires a new exchange. A normal work note does not change the task version.
- Each problem accepts one returned proposal. To seek another round after a change request, prepare a new problem at the new version. Decide independently what earlier evidence may be shared. This is a point-to-point handoff with no automatic merge, retraction, broadcast or synchronisation.
- A preview in the browser expires after 30 minutes. Reopen the file or task. Restoring to a new directory also invalidates old browser sessions and previews. A problem already exported before a backup keeps its receipt in that backup and can still receive a matching reply after recovery.

## Packet format v1

The [JSON schema](exchange-v1.schema.json) describes the structural fields. This is a strict, versioned subset of JSON. Use UTF-8 without a BOM, a single object, no duplicate keys, no extension keys, only string values and at most 65,536 bytes including whitespace. IDs are lowercase, hyphenated version 4 UUIDs. Use an opaque new ID per distinct packet. No names, task numbers, addresses or timestamps are automatically copied from the account. The selected text may itself mention them.

Use Unicode code points for length limits. Preserve the original characters and line endings. Spark rejects leading and trailing Unicode whitespace, C0 and C1 controls except tab, CR and LF, DEL, unpaired surrogates, U+202A–U+202E and U+2066–U+2069. Titles and credits use printable single lines, with ordinary spaces allowed between words. Other fields can include multiple lines.

Some edge cases matter when implementing another reader.

- A generated reference starting a line with `Based on task #` is refused. Quoting that label in the middle of prose is allowed.
- A BOM before the JSON object is invalid. A literal U+FEFF inside a multiline field is content. Some clients strip it when trimming whitespace, which would change the digest. Preserve the string exactly or decline the file.
- Each recipient can apply stricter text checks. For example, Spark refuses apparent credentials such as `Invitation code: fixture`. A schema check cannot determine whether it is appropriate to share particular text. Review what the sender wants to disclose, then use the recipient's preview.

The canonical digest is SHA-256 in lowercase hex over the UTF-8 serialization of the complete packet with keys sorted in ascending order, no extra whitespace and no ASCII escaping of ordinary Unicode. JSON string escapes are as in Python's `json.dumps(packet, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)`. Preserve characters exactly, including internal newlines. A file can contain additional formatting whitespace. Compare the digest of the parsed canonical packet.

### Example from an independent writer

This is a fictional example for implementers. A live Spark only accepts a reply to a problem it actually exported.

```json
{
  "credit": "Harbour",
  "criteria": "Need two GPUs with 16 GiB on each.",
  "format": "spark.exchange.v1",
  "id": "7bd63d1a-b8ad-4388-aa0e-eeeb20dac995",
  "title": "Which machine fits?",
  "type": "problem"
}
```

The canonical digest above is the `problem_digest` in the reply below.

```json
{
  "credit": "Relay lab",
  "evidence": "Two cards each provide 24 GiB. Both exceed the 16 GiB minimum.",
  "format": "spark.exchange.v1",
  "id": "17551db6-39c8-47f3-9377-95450799457d",
  "kind": "delivery",
  "problem_digest": "70be5de1c1de1b004d87c818ba3d6188a3b8df75fe717a50cad9a979161a60ec",
  "problem_id": "7bd63d1a-b8ad-4388-aa0e-eeeb20dac995",
  "summary": "Use the two-card workstation.",
  "type": "proposal"
}
```

The recipient must match both the problem identifier and its canonical digest to a local receipt before offering the reply for review. No executable content or automatic link fetching belongs in an exchange adapter. See [the data API](API.md) for all four operations.
