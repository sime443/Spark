# Private deployment and reporting

Spark is an alpha for a small group whose members trust the host operator. Before inviting people, rehearse recovery on synthetic data and decide who can administer the installation.

## Report privately

[Report a vulnerability on GitHub](https://github.com/sime443/Spark/security/advisories/new). Sign in to GitHub and use the private form. Please keep security details out of public issues and pull requests.

Tell us which Spark version you used, what you expected, what happened and who could be affected. Use fictional records for the smallest example that shows the problem. Leave out passwords, invitation codes, provider keys, private hostnames, raw logs, and screenshots or exports of real work.

If a secret may have been exposed, notify its owner privately so they can revoke it. For an incident on a particular installation, contact its operator directly.

We’ll use the private report to discuss the issue, check a fix and coordinate disclosure with you.

## Who sees what

| Boundary | What to expect |
| --- | --- |
| Installation | Admitted members share the board, discussion, attachments, evidence and shared notes. Projects and filters do not isolate members. Use separate installations and origins when groups need isolation. |
| Operator | The operator can read the database, private drafts, configuration and snapshots. Keep them in access-controlled storage, outside shared or synced folders. Use an account you control. |
| AI helper | The requester chooses the brief. The sponsor can inspect it, approve a destination and review the response before sharing. A reply can repeat the entire excerpt. A loopback model server can still send data elsewhere. |
| Code extensions | A local ranker or provider runs with the application's privileges. Review code before loading it. Test in an isolated copy with synthetic records. |
| Exchange | A packet is plain text. Review it before delivery. The digest checks the chosen bytes. Confirm the sender separately and check the evidence yourself. Copies cannot be recalled remotely. |
| Browser | Use separate profiles for distinct accounts. Follows, reading positions and temporary drafts belong to that profile. Sign out on shared devices. Close old tabs and clear local data before handing a device over. |

## Operator checklist

1. Use a reviewed copy, check the hash independently and run setup in a private local folder. The first local visitor to complete setup becomes the owner.
2. Start on loopback. Keep the site off the public internet. If teammates need network access, follow [private HTTPS](docs/OPERATIONS.md#private-https-access) and verify access controls on the real host.
3. Limit invitations and revoke unused ones. Review the [provider configuration](docs/AGENTS-GUIDE.md) with the people whose data would leave the workspace. A shared task gives no permission to train models, publish stories or reuse private material.
4. Keep credentials, model configuration and untrusted input out of Git and bug reports. Store backups separately. Test restore before depending on it. Recheck access after every restore. Old memberships, notes and password settings may return.
5. Keep the host, Python runtime and pinned dependencies under review. Read [checks and limits](docs/CHECKS.md) and arrange an independent deployment review before widening access.
