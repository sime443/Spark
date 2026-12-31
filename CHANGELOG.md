# Spark v0.1 alpha

This candidate extends the private Prometheus edition. A fresh install has no accounts, tasks, AI keys or imported history.

## For members

- Open **Help** in the workshop or [follow two friends making a poster](docs/FRIDAY.md). See how to ask for a hand, pick a job, share a draft and ask for changes.
- [Try the night market](docs/GALAXY.md#offline-tour) with no server. Step through a fictional team's proposal, independent review and next question.
- Follow ideas and review changes in one [Live Galaxy](docs/GALAXY.md). Group rings separate the state of work from the people participating.
- Use [Workshop](docs/WORKSHOP.md) to compare two approaches, challenge them and draft a handoff. The worked example needs no AI. A real submission requires a second human's review.
- Keep a private draft, or choose exactly which brief goes to a helper. Provider use remains optional and supervised.

## For people changing Spark

- Replace Graph or Chimera independently in [Memory](docs/RECALL.md). Compare four retrieval methods on the same [fictional theatre log](laboratory/README.md).
- Run a [local check](CONTRIBUTING.md) and produce a repeatable ZIP using the reviewed Git tree.
- The [data interface](docs/API.md) stays independent of the map.
- A [terminal example](examples/README.md) lists tasks awaiting review with either fictional records or a signed-in client.

## For operators

Version 0017 adds workshop sessions and roles. Use [backup and recovery](docs/OPERATIONS.md) to migrate into a new directory. Keep the older application and data together until the new copy passes its checks. Setup on an existing older database will ask you to migrate separately.

A restore now cancels all unshared AI requests, including manual copies and drafts. This avoids resuming a request on permission that may have changed since the snapshot. The restored owner can finish a role by hand. Shared answers and the owner's selected workshop notes survive. Check for older memberships and content that should have been withdrawn before reopening access.

## Limits

This alpha targets a small trusted group per installation. The web app uses SQLite and polls for updates. Exchange moves individual reviewed files between installations. A host operator controls both the data and the optional model connections. Worker roles accept text proposals. Spark does not give a model terminal access, unattended hiring or automatic merge rights. Read the [security notes](SECURITY.md) before using real data.
