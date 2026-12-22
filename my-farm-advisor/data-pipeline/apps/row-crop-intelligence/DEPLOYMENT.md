# Row Crop Intelligence — Dokploy Deployment Notes

These notes describe the production container image and the external read-only
runtime mount for the ELVTR Row Crop Intelligence dashboard. They prepare the
deployment files only; they do not copy runtime data, create containers,
modify Dokploy or DNS, or deploy the application.

## Dokploy application settings

| Setting | Value |
|---|---|
| Repository | `sbcdharm/my-farm-advisor-skills` (branch/commit containing this app) |
| Build directory / build context | `my-farm-advisor/data-pipeline/apps/row-crop-intelligence` |
| Dockerfile location | `Dockerfile` inside that build directory (repo path: `my-farm-advisor/data-pipeline/apps/row-crop-intelligence/Dockerfile`) |
| Internal container port | `8505` |
| Exposed protocol | HTTP/WebSocket through Dokploy's Traefik route; **do not publish a host port** |
| Suggested domain | `dashboard.dharm-board.com` |
| Required environment variable | `DATA_PIPELINE_DATA_ROOT=/runtime` |
| Read-only mount | host runtime directory (e.g. `/srv/row-crop-intelligence/runtime`) → `/runtime` (`ro`) |
| Container user | non-root `appuser` (UID/GID `10001`) |
| Privileged mode / Docker socket | none; do not mount `/var/run/docker.sock` |
| Restart policy | `unless-stopped` or `always` |
| Suggested resource limits | memory `512Mi`–`1Gi`, CPU `0.5`–`1.0` (host has ~11.7 GiB RAM and no swap) |

Dokploy should build the image from the app directory as its build context.
The image copies only `app.py`, `src/`, and the pinned `requirements.txt`;
tests, documentation, caches, virtual environments, secrets, and runtime data
are excluded by `.dockerignore` and are not part of the image.

## Container behavior

- **Python and Streamlit:** `python:3.12-slim` (validated environment used
  Python 3.12.16) with exact production versions pinned in
  [`requirements.txt`](requirements.txt).
- **Network binding:** Streamlit runs on `0.0.0.0:8505` with headless mode,
  file watching disabled, and usage statistics disabled.
- **Non-root:** the process runs as `appuser`; the container needs no
  privileged capabilities and no Docker socket.
- **Read-only runtime:** the app reads
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/...` and never writes to the
  mounted runtime tree. Mount the host directory read-only at `/runtime`.
- **Health check:** the Docker `HEALTHCHECK` runs as `appuser`, validates the
  required runtime configuration with `src.config.load_config()`, and requests
  `http://127.0.0.1:8505/_stcore/health`, expecting `ok`. This catches both
  missing/misconfigured runtime paths and a failed Streamlit server. Docker
  health status is informational; the restart policy handles process crashes.
- **Optional Mapbox key:** the default CARTO Voyager basemap is keyless and
  requires no server secret. If satellite imagery is desired later, set
  `MAPBOX_API_KEY` as a Dokploy secret; never commit it.
- **No shared-service access needed:** the dashboard does not need database,
  LiteLLM, or SeaweedFS credentials or network access. The browser loads map
  tiles directly.

## Runtime data: stage separately from Git

Do **not** commit, package, or copy runtime datasets into the repository, and
do not mount the full runtime tree (about 10.6 GB) or the full 544 MB Iowa
Demo Farm tree. Stage only the read-only dashboard subset on the VPS outside
Git, for example under `/srv/row-crop-intelligence/runtime`.

### Recommended 75-file subset (~26.3 MiB)

| Group | Files | Bytes | Notes |
|---|---:|---:|---|
| Core dashboard runtime | 53 | 3,079,907 (2.94 MiB) | Boundaries, farm tables, metadata, terrain/NDVI summaries and manifests, Assignment #3 tables |
| Exact Data Quality evidence extras | 22 | 24,497,740 (23.36 MiB) | Three DEM TIFs (20,749,478 B), ten per-field daily-weather CSVs (2,191,085 B), nine per-field soil evidence files (1,557,177 B) |
| **Total** | **75** | **27,577,647 (26.30 MiB)** | Preserves the verified Data Quality evidence text |

The 53-file core subset is enough to render all seven views, but omitting the
22 evidence files changes Data Quality evidence wording (for example, “DEM
raster file missing” and “per-field file: not present”). Including the
75-file subset preserves the exact verified dashboard behavior.

Required layout below the mount point:

```text
/runtime/
└── data-pipeline/
    ├── growers/ia-grower/farms/iowa-demo-farm/
    │   ├── farm.json
    │   ├── boundary/field_boundaries.geojson
    │   ├── derived/tables/...
    │   ├── manifests/...
    │   └── fields/ia-r1 ... ia-r10/...
    └── eda/
        ├── assignment-2/tables/          # directory must exist; may be empty
        └── assignment-3-phase1/tables/   # four season CSVs
```

`DATA_PIPELINE_DATA_ROOT=/runtime` must point to the **runtime base** (the
parent of `data-pipeline/`), not to `data-pipeline` itself.

### Staging checklist (future operator action; not performed here)

1. Copy the 75 files from the canonical runtime at
   `/home/coder/my-farm-advisor-runtime/data-pipeline` to
   `/srv/row-crop-intelligence/runtime/data-pipeline`, preserving the relative
   paths shown above. Use an explicit file list/tar rather than copying the
   full runtime tree.
2. Create the empty directory
   `/srv/row-crop-intelligence/runtime/data-pipeline/eda/assignment-2/tables`.
3. Verify the staged tree has 75 files and 27,577,647 bytes, and that no
   `__pycache__`, `.venv`, reports, rasters outside the three DEM TIFs, or
   other runtime artifacts were included.
4. Make directories readable/executable (`0755`) and files readable (`0644`)
   for the container's non-root user, then mount read-only at `/runtime`.
5. Keep the runtime copy outside Git; never add these files to the repository
   or image. The three DEM TIFs exceed 1 MB and would also trigger LFS/reviewer
   requirements if tracked.

The app reads the canonical runtime data as-is; staging must not regenerate or
overwrite source datasets. Optional loader/test-compatibility files not
required by the seven rendered views (for example the three Assignment #2
CSVs, 45,230 bytes) may be included later if desired, but are not part of the
75-file subset.

## Dokploy, Cloudflare, and routing

- Create an isolated Dokploy application for this app; do not modify existing
  Coder, LiteLLM, PostgreSQL, SeaweedFS, or other Dokploy services/networks.
- Configure the Dokploy domain route for `dashboard.dharm-board.com` to the
  container's internal port `8505` over HTTPS/WebSocket. Do not publish host
  port 8505.
- Cloudflare proxying, TLS mode, WebSocket support, and caching should be
  verified before deployment. At assessment time the dashboard hostname was
  already proxied by Cloudflare and had no Traefik route; confirm the DNS
  target and SSL mode before changing routing, and avoid changing global
  Cloudflare settings that could affect existing services.
- Streamlit requires WebSocket upgrades; ensure the Cloudflare/Dokploy route
  supports WebSockets and does not cache dynamic Streamlit responses.
- Preserve visible source attribution and licenses (FIBOA/USDA CSB, USDA
  NRCS SSURGO, NASA POWER, USDA NASS CDL, Copernicus Sentinel-2 modified data,
  USGS 3DEP, and the CARTO basemap).

## Validation and rollback

Future image build and verification commands (not run during this preparation
task because the Docker daemon is not available in this workspace):

```bash
cd /home/coder/workspace/final-project/my-farm-advisor/data-pipeline/apps/row-crop-intelligence
docker build -t row-crop-intelligence:local .
docker run --rm -p 127.0.0.1:8505:8505 \
  -e DATA_PIPELINE_DATA_ROOT=/runtime \
  -v /srv/row-crop-intelligence/runtime:/runtime:ro \
  row-crop-intelligence:local
curl -fsS http://127.0.0.1:8505/_stcore/health
```

Rollback at deployment time: stop/remove only the new Dokploy application and
its route; leave the staged read-only data directory and all existing
services untouched. Do not change DNS unless a DNS change was explicitly
required and recorded beforehand.

## Related documentation

- [`README.md`](README.md) — application overview and local workflow
- [`DASHBOARD_INFO.md`](DASHBOARD_INFO.md) — project documentation and data provenance
- [`GUIDE.md`](GUIDE.md) — reusable skill workflow
- [`AGENTS.md`](AGENTS.md) — local skill/app rules
- [`../../README.md`](../../README.md) — data-pipeline documentation
