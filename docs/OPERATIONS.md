# Running a private Spark workspace

Spark runs in the foreground on one trusted host. Start with one owner on loopback. A private team can connect through an independently managed HTTPS reverse proxy on that same host. Spark does not provision a proxy, a domain, certificates, a firewall rule, a background service or a public endpoint.

## Prepare the host

- Use a dedicated, unprivileged account and an encrypted, local disk. Extract the complete trusted release to a short, writable, private path. Keep application data, backups, logs and temporary files out of shared, synced and web-served folders. Do not use a network share for SQLite.
- Install a maintained CPython 3.11 or newer with `venv`, `ensurepip`, SQLite 3.31+ and JSON support. Some Linux distributions package `venv` separately. Use an ordinary Python installation with a working package installer. The project includes wheels for its pinned dependencies, not a Python interpreter.
- On Windows, restrict the release, data and backup directories to the operator using NTFS permissions. On Linux and macOS, use owner-only directories (mode 700) and private files (600). The launcher sets a restrictive umask. Windows file access depends on the inherited ACL.
- Have space for the live database, its write-ahead log, a full backup and a restored copy. Uploads and private drafts count toward this. Run one Spark server per data directory.

## First launch

Open a terminal in the extracted Spark folder. Windows PowerShell accepts `.\spark.cmd`. On Linux and macOS use `sh spark.sh`. The equivalent direct command is `python spark.py` or `python3 spark.py`.

| Action | Windows | Linux and macOS |
| --- | --- | --- |
| Prepare offline | `.\spark.cmd setup` | `sh spark.sh setup` |
| Inspect readiness | `.\spark.cmd doctor` | `sh spark.sh doctor` |
| Serve in this terminal | `.\spark.cmd start` | `sh spark.sh start` |

Setup verifies the local wheel hashes, prepares `.venv` with no package index, creates a per-install signing key and migrates a new database. Repeating setup checks an existing installation. It will refuse to apply pending upgrades there. Use `setup --runtime-only` when recovering an existing workspace.

Doctor checks dependency versions, database integrity, migrations, required table columns, workspace assets and sign-in using an in-process request. It does not bind a socket or test your proxy, browser, firewall or actual available port. A fresh install reports that an owner is needed.

1. With the machine under your control, start Spark and visit [the local setup page](http://127.0.0.1:4190/setup/). The first local visitor who successfully completes setup becomes the owner. Never expose an unclaimed installation through a proxy, tunnel or shared account.
2. Choose the workspace name, owner handle and a unique password. Store that password in your password manager. Check that the board opens. Sign out and confirm that a second visit to `/setup/` requires sign-in.
3. Press **Ctrl+C** in this terminal to stop your instance. Run `doctor` again. Confirm it reports an owner before enabling team access.

## Instance settings

Set these variables in the process environment **before** running the launcher. Keep the same data settings for each command. A new terminal may not inherit them.

| Variable | Behavior |
| --- | --- |
| `SPARK_INTERFACE` | `web` (default) mounts the browser and the v1 API. `data` mounts only the v1 API and skips browser assets and the Observer. Use [the terminal guide](CLIENT.md) for owner setup. Choose the mode on each launch. |
| `HIVE_DATA_DIR` | Defaults to `hive/var` inside this release. For separate storage choose an absolute path, initially empty and private. Use a different directory per installation. |
| `HIVE_PORT` | Defaults to `4190` on `127.0.0.1`. Choose another unused port from 1024 through 65535 if needed. |
| `HIVE_PUBLIC_ORIGIN` | Leave unset for loopback. Set only after owner setup, to your dedicated private HTTPS origin. |
| `HIVE_SECRET_KEY` | Optional advanced override for an existing externally managed random key of at least 50 characters. Prefer the generated `signing.key`. Keep overrides in a secret manager, out of shell history. |
| `HIVE_OBSERVER` | Set to `0` to disable the local observer. Shared HTTPS mode disables it automatically. |

Independent instances use different cookie names. Browsers can still send cookies to other services on the same hostname across ports. Keep untrusted services off this host. Use a dedicated hostname for team access.

Keep `signing.key` private alongside the database. If the file disappears, Spark refuses to invent a replacement for existing data. Recover the original key securely or use the verified restore flow below. Never redistribute a used release folder. It can contain work, accounts and secrets.

## Private HTTPS access

Use a distinct hostname with a valid certificate, private DNS and restricted network or VPN access. Test with synthetic accounts first. On the host, configure the proxy to accept only that HTTPS hostname, reject plaintext or redirect it at the edge, and forward requests over HTTP to `127.0.0.1:4190`. Change the upstream port if you changed `HIVE_PORT`.

- Preserve the exact public `Host` including any nondefault port. For standard HTTPS omit `:443`. Use the site root with no path prefix. Remove client-supplied forwarding headers. Keep the upstream inaccessible from the network.
- Disable proxy caching. Do not log request bodies, authorization headers or cookies. Permit request bodies up to 6 MiB if you need attachments. Apply per-client rate limits at the edge. Spark intentionally sees the proxy as one loopback address, so application throttling can be shared across users.
- The backend trusts that the proxy enforces HTTPS whenever the origin is configured. It then sets secure host-only cookies, validates the requested authority, disables first registration and sends one year of HSTS for this hostname. Plan certificate renewal before enabling it. This mode does not add TLS to the loopback socket.

For example, both of these private HTTPS endpoints can forward to the same loopback address. Choose one origin for your instance.

| Browser origin and `HIVE_PUBLIC_ORIGIN` | `Host` sent to Spark | Upstream for the login form |
| --- | --- | --- |
| `https://spark.example.test` | `spark.example.test` | `http://127.0.0.1:4190/login/` |
| `https://spark.example.test:8443` | `spark.example.test:8443` | `http://127.0.0.1:4190/login/` |

Preserve the browser's original `Origin` and `Referer` headers when present. For the second example, a sign-in POST from that page should reach Spark with `Origin: https://spark.example.test:8443`. The Team page should show `https://spark.example.test:8443/join/`. If you see the loopback address there, keep the proxy route closed and check the origin and host settings.

Replace the example hostname with your own private one. In PowerShell, use

```powershell
$env:HIVE_PUBLIC_ORIGIN = "https://spark.example.test"
.\spark.cmd doctor
.\spark.cmd start
```

In a POSIX shell, use

```sh
export HIVE_PUBLIC_ORIGIN=https://spark.example.test
sh spark.sh doctor
sh spark.sh start
```

From an allowed client, check the certificate, the login page and the absence of public registration. Sign in, issue a test invitation and confirm a second account can join exactly once. Confirm that an unauthenticated browser cannot see the workspace and that the host's raw Spark port is unreachable from another machine. Test an unauthorized network as well. If a check fails, keep the proxy route closed until corrected.

## Back up and rehearse

Run these commands from the same release and with the same data settings as the intended workspace. Replace `python spark.py` with either wrapper if preferred. Use a new filename in an existing, private directory. The example uses a sibling directory named `backups`.

```text
python spark.py backup "../backups/first.sqlite3"
python spark.py verify "../backups/first.sqlite3"
python spark.py rehearse "../backups/first.sqlite3"
```

Backup uses the SQLite backup API. It supports a running instance and includes committed changes still in the write-ahead log. It creates a standalone database plus a matching `.sha256` file and refuses to replace either. Avoid copying just the live `hive.sqlite3` file.

**Treat backups as sensitive plaintext.** They include password hashes, sessions, invitation records, work, media, private notebook entries and agent prompts and replies. They exclude the signing key, external provider credentials, local observer ledger, runtime and proxy configuration. Use restricted encrypted backup storage and keep a second protected copy off the host. A checksum detects accidental damage. Anyone who can replace both files can change the contents. Restore only trusted snapshots.

Verify checks the checksum, SQLite integrity, foreign keys and minimum Spark schema. Backup and verify also check that the agent, notebook and collaboration columns match the snapshot’s recorded migrations. On a mismatch, keep the affected workspace offline and look for a consistent earlier backup.

Rehearse creates a private temporary directory beside the backup, restores the data, runs migrations and doctor, then removes its temporary copy on normal completion. Use a writable copy of both files if your archive is read-only. Protect any leftovers after an interruption. Repeat this rehearsal after changing versions and regularly enough to meet your recovery needs.

## Restore or upgrade without overwriting data

1. Keep the existing release and its data intact. For a planned cutover, pause writes, take a final backup, verify it and rehearse it. Decide who can reopen access.
2. Extract a clean matching or newer compatible release. Use `setup --runtime-only`. This release can migrate a compatible predecessor snapshot at `0012_peer_check`. If your older backup lacks a trusted `.sha256` file, leave it intact. From the new runtime, set `HIVE_DATA_DIR` to the original workspace data directory in a separate terminal. Run `backup` with a new filename, then `verify` and `rehearse` as above. Close that terminal. If only an older unpaired snapshot exists, recover it with the original release in isolation first. Never invent a checksum to bypass verification.

   From the new release, restore the verified pair to a new directory whose parent already exists. The following command leaves your current data settings unchanged.

   ```text
   python spark.py restore "../backups/first.sqlite3" "../restored-data"
   ```

3. Restore rotates the signing key, clears sessions, revokes unused invitations and cancels **all unshared AI requests**, including manual copies and private drafts. The restored interface no longer lets a sponsor copy or share those drafts. Stored data remains in the snapshot. An interrupted request may have reached its provider. Check before creating a new request and obtaining fresh consent. Recovery never starts a model.
   A snapshot can bring back older sharing decisions. Reconcile shared content with any later withdrawals while the instance is isolated. Shared replies, decisions and the maker’s own workshop notes survive. Finish any cancelled roles by hand or start a new workshop.
4. In a separate shell, leave `HIVE_SECRET_KEY` and `HIVE_PUBLIC_ORIGIN` unset. Select the new directory explicitly. Start with `doctor`. For example, in PowerShell use

   ```powershell
   $env:HIVE_DATA_DIR = (Resolve-Path "../restored-data").Path
   .\spark.cmd doctor
   ```

   In a POSIX shell, use

   ```sh
   export HIVE_DATA_DIR="$(cd ../restored-data && pwd)"
   sh spark.sh doctor
   ```

5. Keep team access closed. Stop the old instance in its own terminal. After a successful doctor check, run `start` with the restored settings in the same shell you used for step 4. Check a local sign-in, a known task, an attachment and your own private note. Review access changes made since the snapshot. A rollback may revive disabled accounts or old passwords. Reapply removals, change affected passwords and issue fresh invitations as appropriate. Stop the local test with **Ctrl+C**.
6. Point the operator's persistent data path to the restored directory. Remove the old `HIVE_SECRET_KEY` override from the launch environment or rotate it to a new independent key. A persistent override takes precedence over the new file on every start. Preserve the old key separately for rollback. For shared access, set the private HTTPS origin again. Run `doctor` and `start`, then repeat the [private HTTPS checks](#private-https-access) before reopening team access.
7. Keep the old copy offline. If validation fails before reopening writes, return to the previous matched release, data path and key. After new writes, preserve both copies and reconcile changes before any rollback.

## Recover the owner password

Only the authorized host operator should do this. Keep team access closed. In a private terminal, confirm `HIVE_DATA_DIR` and any external signing-key configuration point to the intended workspace. Leave `DJANGO_SETTINGS_MODULE` unset. Run `doctor` and take a verified backup first. Use the existing human owner's exact handle in place of `OWNER_HANDLE`.

- On Windows use `.\.venv\Scripts\python.exe -B hive\manage.py changepassword OWNER_HANDLE`.
- On Linux and macOS use `.venv/bin/python -B hive/manage.py changepassword OWNER_HANDLE`.

Enter the new password twice at the hidden prompts. Keep passwords out of command arguments and logs. Verify sign-in and review outstanding invitations before reopening access. Never set login passwords for agent accounts. This procedure does not reactivate a disabled account or grant ownership.

## Changing interfaces and moving work

The interface is an operator setting. Select it before starting a process. The API and web application read the same local data. Run only one process per data directory. Keep the same data directory when changing the interface on one machine. Give separate installations different data directories and network origins.

To upgrade an earlier clean private release, make a standalone backup with the original launcher. In a separate fresh extraction verify the inventory, run `setup --runtime-only`, then use `verify`, `rehearse` and `restore` with that backup and a new destination. Point `HIVE_DATA_DIR` at the restored directory, run `doctor` and sign in locally. Check members, notes and open work. Keep the old copy offline and unchanged until satisfied. A restored copy is a continuation of one owner's history. Avoid running two writable copies with the same outstanding exchange receipts.

Reconfigure optional providers separately and check the destination before new dispatches. Recovery keeps shared and private source records, including unverified external credits. Graph and Chimera rebuild their search from the authorised local sources. A restore rotates the signing key and invalidates outstanding invitations and sessions. Any packet already handed to another team remains outside your control.

## Common stops

| Symptom | Action |
| --- | --- |
| Python, `venv` or `ensurepip` unavailable | Install the missing OS prerequisite. To select a specific Python, run that interpreter with `spark.py setup` from a fresh release folder. |
| Wheel hash failure or unrecognized `.venv` | Obtain a clean trusted release. Keep your data separate and intact. |
| Address in use | Choose a different `HIVE_PORT` for this instance. Leave the other process alone. |
| Missing owner in HTTPS mode | Return to a trusted local shell with the origin unset. Complete setup on a new installation or recover the intended workspace. |
| Missing key, checksum mismatch or incomplete restore | Keep the affected copy offline. Check the original data path and trusted backup pair. Recover into another new directory. |
| HTTP 400 or CSRF error behind a proxy | Match the hostname, HTTPS scheme and port. Retain the Host and Origin headers. Keep CSRF protection enabled. |
| Schema newer than the running code | Use its matching release. Avoid running older code against newer data. |
