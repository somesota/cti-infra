# MWDB + Karton stack

A malware sample repository ([MWDB](https://github.com/CERT-Polska/mwdb-core)) with a
[Karton](https://github.com/CERT-Polska/karton) pipeline that triages every upload: fingerprints, YARA matches,
unpacking, configuration extraction. The analysis is static: no service runs a sample.

## 1. Quick start

Requirements: Docker Engine with Compose v2, GNU make, Python 3 (standard library only), about 4 GB of memory (more while a large sample is analysed: see `MAX_SAMPLE_MB`, section 3.5).

```bash
make install
```

MWDB is then served at `http://127.0.0.1:8081`. The account is `admin`; its password is `MWDB_ADMIN_PASSWORD` in
`secrets/mwdb.env`. For an analyst's tools, the non-admin user `analyst` has its API key in `secrets/analyst.env`.

The command creates the settings and the secrets, builds the images, starts the 12 services, creates the analyst's
key and prints their state.
It needs no manual step in MWDB. It can be run again after a failure: no step overwrites an existing file, key or
volume.

A new installation has an empty content folder: uploads receive fingerprints only. Section 2.2 describes how to add
YARA rules, extractors and unpackers.

## 2. Commands

All commands run from this folder. `make` without argument lists them.

### 2.1 Installation

`make install` runs the following targets in order and stops at the first failure. Each can be run alone.

| Target | Action |
|---|---|
| `make env` | Creates `.env` from `.env.example`, `secrets/mwdb.env` and `secrets/karton.env` with random values, and an empty `secrets/reporter.env`, all of mode 600. Existing files are kept. |
| `make check` | Validates `compose.yaml` with the current settings. |
| `make build` | Builds the three lab images from `services/`. |
| `make up` | Starts MWDB, its database, the Karton broker and the classifier, and waits until they are healthy. |
| `make yara` | Compiles the YARA rules of the content folder (section 2.2). `karton-yara` does not start without a compiled rules file. |
| `make up-workers` | Runs `make modules` and `make reporter-key`, then starts the reporter and the three lab services. |
| `make analyst-key` | Creates in MWDB the user `analyst`, which is not an admin, and an API key written to `secrets/analyst.env`, for the tools of an analyst (a cti-team workspace). The user reads every object, uploads files, adds tags and comments and asks for a re-analysis; it removes nothing and manages nothing. The `MWDB_API_KEY` line of the file is then copied by hand to the client. A file that already holds a key is kept; `ARGS=--renew` replaces the key. |
| `make ps` | Prints the state of every service. |

Targets called by `make up-workers`:

| Target | Action |
|---|---|
| `make modules` | Creates the missing folders of the content folder for `LAB_ORG`. |
| `make reporter-key` | Creates in MWDB the user `karton`, its capabilities, the attribute definitions the services send, and an API key written to `secrets/reporter.env`. A file that already holds a key is kept; `ARGS=--renew` replaces the key. The script logs in with the admin account of `secrets/mwdb.env`. If the admin password was changed in MWDB, the key must be created in the web interface and written to the file by hand. |

### 2.2 Content

The content folder (`MODULES_DIR`, section 3.3) holds the YARA rules and the modules (extractors and unpackers). A change
there is applied with:

| Change | Command | Effect |
|---|---|---|
| YARA rule | `make yara-check` | Compiles the rules and reports the files that do not compile. Installs nothing. |
| YARA rule | `make yara` | Compiles the rules with the image of `karton-yara`, installs the result in `yara-compiled/` and restarts the service. A rule file of `yara/<LAB_ORG>/` that does not compile aborts the command; the running rules are kept. If the service is unhealthy with the new rules, the previous file is restored. |
| Extractor, unpacker | `make reload-modules` | Recreates `karton-config-extractor`, waits until its modules are loaded and lists them. A module that cannot be loaded makes the command fail and print the error. |
| Unpacker limit | `make reload-modules` | Applies `config/unpacker-limits.env`. |

### 2.3 Operation

| Target | Action |
|---|---|
| `make ps` | State of every service. |
| `make logs` | Last log lines of the three lab services. |
| `make stop` | Stops the containers. The volumes are kept. |
| `make up`, `make up-workers` | Start the stack again after `make stop`. |
| `make lint` | Checks the Python code of `services/` with ruff. `FIX=1` applies the fixes and the formatting. Requires [uv](https://docs.astral.sh/uv/). |
| `make lock` | Rewrites the `uv.lock` of each service from its `pyproject.toml`. Requires uv. |
| `make test` | Runs the tests of the three build folders of `services/` inside their images. The tests of the extraction service need the package index; the others run without network. |

No target removes a volume.

### 2.4 Upgrade

| Component | Procedure |
|---|---|
| Upstream image | Change one tag in `compose.yaml`, read the release notes, `make check`, recreate the service, `make ps`. |
| Lab service | Edit its source, bump its image tag in `compose.yaml`, then `make check`, `make lint`, `make build`, `make test`, `make up-workers`, `make ps`. See [services/README.md](services/README.md). |

### 2.5 Troubleshooting

`make ps` and `make logs` are the starting point.

| Symptom | Cause and remedy |
|---|---|
| `karton-yara` restarts, its log reports a missing rules file | The rules were not compiled: `make yara`. |
| A lab service restarts in a loop after `make reload-modules` | A module cannot be loaded; the error is in `make logs`. Correct the module or move its folder out of the content folder, then reload. |
| `karton-config-extractor` takes long to become healthy | The service installs the dependencies of its modules at start and needs the package index. |
| A sample receives no configuration and no child | No module has a YARA rule that matches the file, or the classifier did not identify a Windows executable. |
| MWDB reports an analysis as running for several minutes | Karton removes finished tasks with a delay. The steps of the analysis show the real state. |
| An upload is refused with error 413 | The file is larger than `MWDB_MAX_UPLOAD_MB` (section 3.5). A reverse proxy in front of the stack has its own limit (`client_max_body_size` for nginx). |
| A large upload receives no fingerprint and no YARA match | The file is larger than `MAX_SAMPLE_MB` (section 3.5): it is stored, not analysed. |
| MWDB refuses an attribute | Its definition is missing: `make reporter-key` creates the definitions. |

## 3. Design

### 3.1 Pipeline

```
upload ─▶ mwdb ─▶ karton-system ─▶ karton-classifier ─┬▶ karton-fingerprint ───────┐
                  (redis, S3)                          ├▶ karton-yara ──────────────┤
                                                       └▶ karton-config-extractor ──┴▶ karton-mwdb-reporter ─▶ mwdb
                                                              │ children
                                                              └──────▶ back to karton-classifier
```

MWDB sends each upload to Karton. The classifier identifies the file type and the three lab services consume the
classified task in parallel. Each sends its result to the reporter, which writes it to MWDB. A file recovered by an
unpacker module re-enters the pipeline as a child sample.

### 3.2 Services

One Compose project of 12 services, in two start steps: the base (`make up`), then the profile `reporter`
(`make up-workers`), which needs a running MWDB to obtain its API key.

| Service | Image | Role |
|---|---|---|
| `mwdb`, `mwdb-web` | `certpl/mwdb`, `certpl/mwdb-web` | repository API and web interface |
| `mwdb-postgres`, `mwdb-redis` | `postgres`, `redis` | MWDB database and rate-limit store |
| `karton-system`, `karton-redis`, `karton-minio` | `certpl/karton-system`, `redis`, `pgsty/silo` | Karton broker, its queues and its S3 storage |
| `karton-classifier` | `certpl/karton-classifier` | file type identification |
| `karton-mwdb-reporter` | `certpl/karton-mwdb-reporter` | writes results to MWDB (profile `reporter`) |
| `karton-fingerprint` | lab image | fingerprints (profile `reporter`) |
| `karton-yara` | lab image | YARA classification (profile `reporter`) |
| `karton-config-extractor` | lab image | configuration extraction and unpacking (profile `reporter`) |

The S3 storage is [Silo](https://github.com/pgsty/silo), a maintained fork of MinIO. The service and its volume keep
the name `minio`.

Results written to MWDB by the lab services:

| Service | Input | Result on the sample |
|---|---|---|
| `karton-fingerprint` | executables, memory dumps | attributes `imphash`, `authentihash`, `richhash`, `richpvhash`, `tlsh`, `pe_sections` |
| `karton-yara` | executables, dumps, documents, scripts | attribute `yara_matches`, one `<namespace>:<rule>` per match |
| `karton-config-extractor` | Windows executables | config object of family `config:<Family>`; tags `config:<family>` and `ripped:config:<family>`. From an unpacker module: its tags; each recovered file as a child sample |

`karton-config-extractor` runs the modules of the content folder. A module can extract a configuration, unpack
children, or both. Without modules the service starts and skips every sample. The source, the Karton headers and the settings of the three lab services are documented in
[services/README.md](services/README.md).

### 3.3 Content folder

Rules and modules are not part of the images. The services read them from `MODULES_DIR`, mounted read-only. The
default is [`modules/`](modules/README.md) in this folder, which is empty and not committed. `LAB_ORG` names the
subfolders that hold the lab's own content.

```
modules/
├── yara/<LAB_ORG>/          YARA rules of the lab; third-party rule sets in other folders of yara/
└── extractors/<LAB_ORG>/    configuration extractors and unpackers, one folder per family
```

Extractors and unpackers are [MACO](https://github.com/CybercentreCanada/Maco) classes. Each family folder has a
`requirements.txt`, installed by the service into a virtual environment of that folder at start. A module is code
that the services import and run: it must be reviewed before it is placed in the content folder.

### 3.4 Files

| Path | Content | In git |
|---|---|---|
| `compose.yaml` | services, images, limits | yes |
| `Makefile` | operator commands | yes |
| `.env.example`, `.env` | settings, no secret | example only |
| `secrets/*.env` | `mwdb.env`, `karton.env`, `reporter.env`, and `analyst.env`, mode 600 | no |
| `config/unpacker-limits.env` | limits of single unpacker modules | yes |
| `config/mwdb-web.conf.template` | nginx site of `mwdb-web`: the template of the image, with longer timeouts for large uploads | yes |
| `config/excluded-rules.txt` | YARA rule files excluded from the compiled rules | yes |
| `services/` | source of the three lab images | yes |
| `scripts/` | scripts called by the `make` targets | yes |
| `modules/` | default content folder | README only |
| `yara-compiled/` | compiled rules, written by `make yara` | no |
| `compose.lan.example.yaml` | optional binding on one LAN address | yes |

### 3.5 Settings

The settings are in `.env`. None is a secret.

| Variable | Default | Meaning |
|---|---|---|
| `STACK_NAME` | `somesota-mwdb` | Compose project name. It names the containers and the volumes: a new value starts an empty stack. |
| `MWDB_BIND_ADDRESS`, `MWDB_WEB_PORT` | `127.0.0.1`, `8081` | address and port of the web interface on the host |
| `MWDB_MAX_UPLOAD_MB` | `1000` | Largest upload MWDB accepts, in megabytes. nginx and MWDB refuse a larger request (the file plus a few hundred bytes of form data). `karton-classifier` and `karton-mwdb-reporter` read a whole sample into memory: their `mem_limit` in `compose.yaml` is sized for 1000 and must be raised before this value. |
| `MAX_SAMPLE_MB` | `1000` | Largest sample the three lab services analyse, in megabytes. A larger upload is stored and classified only; the unpacker modules also skip a larger child. The temporary space (`tmpfs`) and the memory (`mem_limit`) of these services in `compose.yaml` are sized for 1000: they must be raised before this value. A sample near the limit takes about 11 GB of memory across the services while it is analysed; on a smaller host, lower this value. |
| `MODULES_DIR` | `./modules` | content folder, absolute path |
| `LAB_ORG` | `somesota` | name of the lab's subfolders in the content folder |
| `CONFIG_EXTRACTOR_FAMILY_PREFIX` | `config:` | prefix of config families and of their tags. An empty value removes it; the tags can then collide with family tags set by an analyst. |
| `YARA_COMPILED_DIR` | `./yara-compiled` | folder of the compiled rules |

### 3.6 Security

- **Static analysis only.** The services read the bytes of a sample. No service runs a sample or a file recovered
  from it.
- **Loopback binding.** MWDB listens on `127.0.0.1`. `compose.lan.example.yaml` adds one LAN address. Wider exposure
  requires a reverse proxy with TLS. Binding `0.0.0.0` is not supported.
- **Confined workers.** Karton workers run as a non-root user, with a read-only root filesystem, no capability and
  `no-new-privileges`, on a network without a route to the outside.
- **Egress of one worker.** `karton-config-extractor` is also attached to the `egress`
  network. It installs the dependencies of its modules at every start, and an extractor can fetch a dead drop from
  an allowlisted host (`CONFIG_EXTRACTOR_RESOLVE_DEAD_DROPS`). It parses untrusted files, so this is an accepted
  exposure. Restriction to a package mirror is not implemented.
- **Secrets.** Secrets are files of mode 600, outside git. No secret is a command argument or a value in
  `compose.yaml`.

### 3.7 Data

| Volume | Content | Backup |
|---|---|---|
| `mwdb_postgres_data` | MWDB database | yes, with `pg_dump` in `mwdb-postgres` |
| `mwdb_uploads` | sample files | yes |
| `karton_redis_data`, `karton_minio_data` | Karton queues and files in transit | no |
| `karton_extractor_work` | module environments and download cache, rebuilt at start | no |

The volumes belong to the Compose project named by `STACK_NAME`.

### 3.8 Rules for changes

These rules apply to contributors and to AI agents working in this folder.

- No sample is run, and no service that runs samples is added.
- Files of `secrets/` are not read, printed or committed. No secret is written to `compose.yaml`, to `.env` or to a
  command line.
- No volume, and no `STACK_NAME` in use, is removed without the consent of the owner of the installation.
- Operations go through `make`. A task without a target gets a new target, not a documented `docker` command.
- Additions are pinned: an image by tag (the base of a lab image by digest), a Python package by exact version in
  `pyproject.toml` and by hash in `uv.lock`.
- A change to a lab service follows the procedure of section 2.4.
- A change to a setting, a file or a command is documented in this README in the same commit.
