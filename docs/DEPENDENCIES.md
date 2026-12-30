# Bundled software

Spark includes the following unmodified Python distribution archives for offline installation. Each wheel retains its upstream notices and license texts. Open it as a ZIP and look inside the versioned `.dist-info` directory. The launcher checks every wheel against [the pinned hashes](../hive/requirements.txt).

| Package | Version | Purpose | Notices within the wheel |
| --- | --- | --- | --- |
| Django | 5.2.19 | Web framework, authentication, sessions and database migrations | `licenses/LICENSE`, `licenses/LICENSE.python`, `licenses/AUTHORS` |
| asgiref | 3.13.0 | Django runtime dependency | `licenses/LICENSE` |
| sqlparse | 0.6.1 | SQL parsing for Django | `licenses/LICENSE`, `licenses/AUTHORS` |
| tzdata | 2026.6 | Time zones on Windows | `licenses/LICENSE`, `licenses/licenses/LICENSE_APACHE` |
| waitress | 3.0.2 | Foreground application server | `LICENSE.txt` |

The operator supplies Python and its bundled SQLite library. The interactive interface uses browser APIs and local assets. A JavaScript build toolchain is unnecessary. The optional JavaScript tests use Node.js. Model software, weights, API subscriptions and HTTPS infrastructure are separate.

Treat the package and the inventory as one version. A checksum can detect changes relative to a trusted copy. Obtain the expected ZIP hash through a trusted channel before running anything from an archive. Review runtime and dependency updates before each rollout and use a separate test copy to rehearse upgrades.
