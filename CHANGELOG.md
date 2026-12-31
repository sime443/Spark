# Spark v0.1 alpha

## Workspace

- Added [task controls and in-app Help](docs/USAGE.md).
- [Live Galaxy](docs/GALAXY.md) groups related tasks, shows review history and tracks followed work in the browser.
- [Workshop](docs/WORKSHOP.md) stores two proposals, a challenge and a handoff for a task. A separate member reviews the submitted result.
- AI requests require a sponsor. Sending a request and sharing the response are separate actions.

## Development

- Spark now uses the [MIT licence](LICENSE). [Bundled dependencies](NOTICE.md) keep their own licences.
- [Graph and Chimera](docs/RECALL.md) support independent rankers. The [retrieval benchmark](laboratory/README.md) runs offline.
- The [v1 API](docs/API.md) supports browser-independent clients. The [review queue](examples/README.md) uses the read-only task listing.
- [Release tools](CONTRIBUTING.md) build a reproducible ZIP from the reviewed Git tree.

## For operators

Version 0017 adds workshop sessions and roles. Use [backup and recovery](docs/OPERATIONS.md) to migrate into a new directory. Keep the older application and data together until the new copy passes its checks. Setup on an existing older database will ask you to migrate separately.

A restore now cancels all unshared AI requests, including manual copies and drafts. This avoids resuming a request on permission that may have changed since the snapshot. The restored owner can finish a role by hand. Shared answers and the owner's selected workshop notes survive. Check for older memberships and content that should have been withdrawn before reopening access.

## Limits

This alpha targets a small trusted group per installation. The web app uses SQLite and polls for updates. Exchange moves individual reviewed files between installations. A host operator controls both the data and the optional model connections. Worker roles accept text proposals. Spark does not give a model terminal access, unattended hiring or automatic merge rights. Read the [security notes](SECURITY.md) before using real data.
