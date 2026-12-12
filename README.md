# somesota infra

Two Docker Compose stacks for malware analysis on one machine: an MWDB sample repository that triages every upload,
and an OpenCTI knowledge base. Each stack is independent and driven by `make`. The analysis is static: no service
runs a sample. The repository holds no sample, no secret and no analysis data.

| Stack | Content | Memory | Address |
|---|---|---|---|
| [`mwdb/`](mwdb/README.md) | MWDB, Karton, and four services that add fingerprints, YARA matches, unpacked children and extracted configurations to every upload | about 4 GB | `http://127.0.0.1:8081` |
| [`opencti/`](opencti/README.md) | OpenCTI with its worker, MITRE ATT&CK pinned to one release, and a STIX importer that requires approval of each import | about 8 GB | `http://127.0.0.1:8080` |

## 1. Quick start

Requirements: Docker Engine with Compose v2, GNU make, Python 3 (standard library only). OpenCTI also requires
`vm.max_map_count >= 262144`.

```bash
git clone https://github.com/somesota/infra && cd infra
make -C mwdb install
make -C opencti install
```

Each command creates the settings and the secrets of its stack, starts the services and prints their state. Either
stack can be installed without the other. The commands can be run again after a failure: no step overwrites an
existing file, key or volume.

| Stack | Address | Account |
|---|---|---|
| MWDB | `http://127.0.0.1:8081` | `admin`, password `MWDB_ADMIN_PASSWORD` in `mwdb/secrets/mwdb.env`. For an analyst's tools: the non-admin user `analyst`, API key in `mwdb/secrets/analyst.env` |
| OpenCTI | `http://127.0.0.1:8080` | `OPENCTI_ADMIN_EMAIL` and `OPENCTI_ADMIN_PASSWORD` in `opencti/secrets/opencti.env`. For an analyst's tools: the read-only account `analyst`, API token in `opencti/secrets/analyst.env` |

State after installation:

- MWDB has an empty content folder: uploads receive fingerprints only, until YARA rules, extractors and unpackers are
  added ([mwdb/README.md](mwdb/README.md), section 2.2).
- OpenCTI imports MITRE ATT&CK in the background, for 30 to 60 minutes on a small host. `make -C opencti queues`
  shows the remaining messages; the import is finished at 0.

## 2. Commands

Commands run from the folder of a stack, or from the repository root with `make -C <stack>`. `make` without argument
lists the targets of a stack.

### 2.1 Common targets

| Target | Action |
|---|---|
| `make install` | Full setup: settings, secrets, images, start, state. |
| `make env` | Creates `.env` from `.env.example` and the secret files. Existing files are kept. |
| `make check` | Validates the compose file with the current settings; in `opencti/`, also the host prerequisite. |
| `make up` | Starts the services and waits until they are healthy. |
| `make ps` | State of every service. |
| `make logs` | Last log lines. |
| `make stop` | Stops the containers. The volumes are kept. |

No target removes a volume.

### 2.2 Targets of one stack

| Stack | Target | Action |
|---|---|---|
| `mwdb/` | `make yara-check`, `make yara` | Compile the YARA rules of the content folder; install them and restart `karton-yara`. |
| `mwdb/` | `make reload-modules` | Make the extractors and unpackers of the content folder live and list them. |
| `mwdb/` | `make build`, `make test`, `make lint`, `make lock` | Development of the four lab services ([mwdb/services/README.md](mwdb/services/README.md)). |
| `opencti/` | `make queues`, `make counts` | Messages waiting for the worker; objects per type in the knowledge base. |
| `opencti/` | `make attack` | Applies the ATT&CK release set in `.env`. |

The full reference of a stack is its README.

### 2.3 Use with a cti-team workspace

The stacks are the sample repository and the knowledge base of [cti-team](https://github.com/somesota/cti-team)
(section 3.3). Three manual steps connect a workspace to them:

| Connection | Step |
|---|---|
| MWDB triages with the rules and modules of the workspace | In `mwdb/.env`, set `MODULES_DIR` to the absolute path of the workspace's `modules/` folder and `LAB_ORG` to the `--org` value of `cti-team init`. Then `make yara` and `make reload-modules`. |
| The workspace reaches MWDB and OpenCTI | Set `MWDB_URL`, `MWDB_API_KEY`, `OPENCTI_URL` and `OPENCTI_TOKEN` in the workspace `.env`, then run `cti-team doctor` there. The key and the token are those of the `analyst` accounts: `mwdb/secrets/analyst.env` and `opencti/secrets/analyst.env`. |
| Results of an analysis become active | Run the command of the table below. |

| Output of an analysis, in the workspace | Command | Effect |
|---|---|---|
| YARA rule in `modules/yara/<org>/` | `make yara-check`, then `make yara`, in `mwdb/` | Every new upload is scanned with the rule. |
| Extractor or unpacker in `modules/` | `make reload-modules`, in `mwdb/` | Every new upload is unpacked and its configuration extracted. |
| STIX bundle in `reports/<Family>/stix/` | OpenCTI: Data > Import, then approval of the draft | The family is in the knowledge base. |

## 3. Design

### 3.1 Repository layout

```
infra/
├── mwdb/        MWDB + Karton stack: compose.yaml, Makefile, scripts/, services/ (source of the four lab images)
├── opencti/     OpenCTI stack: compose.yaml, Makefile, scripts/
└── LICENSE      MIT License
```

A stack folder is self-contained: its compose file, its Makefile, its settings and its secrets. No file is shared
between stacks, and no stack depends on the other at run time.

### 3.2 Branches

| Branch | Content |
|---|---|
| `main` | Published state: the two stacks above. |
| `development` | Work in progress on the two stacks, merged into `main` when verified. |

### 3.3 Relation to cti-team

The stacks run alone. They were built for [cti-team](https://github.com/somesota/cti-team), a lab in which an AI
assistant analyses malware under the control of an analyst. The lab keeps its data in a workspace folder and uses the
two stacks as platforms.

```
   cti-team  ──creates──▶  workspace  ◀──reads and feeds──▶  infra (MWDB, OpenCTI)
   the method              the data                           the platforms
```

No link between a workspace and the stacks is automatic: section 2.3 lists the steps.

### 3.4 Conventions

- **Settings and secrets.** Settings are in `.env`, secrets in `secrets/*.env` with mode 600. Both are outside git.
  No secret is a command argument or a value in a compose file.
- **Network exposure.** Published ports are bound to `127.0.0.1`. `compose.lan.example.yaml` adds one LAN address.
  Binding `0.0.0.0` is not supported.
- **Pinning.** Images are pinned by tag or digest, Python packages by version and hash.
- **Confinement.** Workers run as a non-root user, with a read-only root filesystem and no capability.
- **Operation.** Every operator action is a `make` target that can be run again. No target removes data.
- **Content.** Rules and modules are code that the MWDB services import and run: they are reviewed before they are
  placed in the content folder.

### 3.5 Licence and credits

This repository is under the MIT License (`LICENSE`). The licence covers what is written here: the
compose files, the Makefiles, the scripts and the four `somesota/karton-*` services. Every other component is an
upstream image or package and belongs to its authors, under its own licence.

| Component | Owner |
|---|---|
| MWDB (`certpl/mwdb`, `mwdb-web`), Karton (`karton-system`, `karton-classifier`, `karton-mwdb-reporter`) | CERT Polska |
| OpenCTI platform, worker and connectors | Filigran |
| MITRE ATT&CK data | The MITRE Corporation |
| configextractor-py and Maco, the engine and model of the extraction services | Canadian Centre for Cyber Security |
| Silo, the MinIO fork used as S3 storage (`pgsty/silo`) | PGSTY, from MinIO by MinIO, Inc. |
| PostgreSQL, Redis, RabbitMQ, Elasticsearch | their respective projects and vendors |
