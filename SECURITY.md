# Private deployment and reporting

Spark is an alpha for a small group whose members trust the host operator. Before inviting people, rehearse recovery with made-up tasks and decide who can administer the installation.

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

## Report privately

Contact the operator or maintainer privately through the channel that supplied this build. Include the version, expected behaviour, observed behaviour and the smallest reproduction using fictional records. Withhold real messages, URLs to private hosts, sign-in details, invitation codes, provider values, exports, screenshots of real work and raw logs. If a real secret may have been exposed, notify its owner privately so it can be revoked.

Do not put sensitive details into a public issue or pull request. A public security contact and a disclosure process still need the project owner's approval before publication.
