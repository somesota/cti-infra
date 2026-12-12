# OpenCTI stack

A threat intelligence knowledge base ([OpenCTI](https://github.com/OpenCTI-Platform/opencti)) with its worker and two
connectors: MITRE ATT&CK, pinned to one release, and the STIX file importer, which places every imported bundle in a
draft that requires approval.

## 1. Quick start

Requirements:

- Docker Engine with Compose v2, GNU make, Python 3 (standard library only).
- `vm.max_map_count >= 262144` on the host, required by Elasticsearch.
- About 8 GB of memory and a few GB of disk.
- Network access for the image pulls and for the ATT&CK download from `raw.githubusercontent.com`.

```bash
make install
```

OpenCTI is then served at `http://127.0.0.1:8080`. The account is `OPENCTI_ADMIN_EMAIL` with `OPENCTI_ADMIN_PASSWORD`,
both in `secrets/opencti.env`. For an analyst's tools, the read-only account `analyst` has its API token in
`secrets/analyst.env`.

The command creates the settings and the secrets, checks the host, starts the 8 services, creates the analyst's
read-only account and prints their state. The
first start takes several minutes. The command can be run again after a failure: no step overwrites an existing file
or volume.

After the start, the platform imports MITRE ATT&CK in the background, for 30 to 60 minutes on a small host:

```bash
make queues              # messages waiting for the worker; the import is finished at 0
make counts              # objects per type; about 970 attack-pattern, 870 malware, 190 intrusion-set for v20.1
```

## 2. Commands

All commands run from this folder. `make` without argument lists them.

The compose file reads its values from two files, `secrets/opencti.env` then `.env`, which a plain `docker compose`
command does not load. Operations therefore go through `make`. The equivalent command is
`docker compose --env-file secrets/opencti.env --env-file .env <command>`.

### 2.1 Installation

`make install` runs the following targets in order and stops at the first failure. Each can be run alone.

| Target | Action |
|---|---|
| `make env` | Creates `.env` from `.env.example`, and `secrets/opencti.env` with random values, mode 600. Existing files are kept. |
| `make check` | Checks `vm.max_map_count` and validates `compose.yaml` with the current settings. |
| `make up` | Starts the services and waits until they are healthy. |
| `make analyst-key` | Creates in OpenCTI the service account `analyst` and an API token written to `secrets/analyst.env`, for the tools of an analyst (a cti-team workspace). The account reads the knowledge, the dashboards and the investigations shared with it, under every marking; it creates, changes and removes nothing, and has no password for the web interface. The `OPENCTI_TOKEN` line of the file is copied by hand to the client. A file that already holds a token is kept; `ARGS=--renew` replaces the token. |
| `make ps` | Prints the state of every service. |

### 2.2 Operation

| Target | Action |
|---|---|
| `make ps` | State of every service. |
| `make logs` | Last log lines of the platform, the worker and the two connectors. |
| `make queues` | Messages waiting in RabbitMQ, per queue. An import is finished when the counts are at 0. |
| `make counts` | Number of objects per type in the knowledge base, read from Elasticsearch. |
| `make attack` | Applies `MITRE_ATTACK_VERSION` of `.env`: recreates the MITRE connector. |
| `make stop` | Stops the containers. The volumes are kept. |
| `make up` | Starts the stack again after `make stop`, or applies a change of `.env`, of the secrets or of `compose.yaml`. |

No target removes a volume.

### 2.3 Import of a STIX bundle

1. In the web interface, Data > Import: upload the bundle. For the bundles of a cti-team workspace, upload
   `reports/<FamilyName>/stix/bundle_<FamilyName>_TLP-CLEAR.json` first, then the stricter TLP levels.
2. The connector creates a draft, not objects. The draft is opened from the file row or from the Drafts page and
   reviewed. **Approve draft** writes it to the knowledge base.
3. A newer bundle of the same family updates the same objects, because the bundles of the lab use deterministic
   identifiers. Bundles of different families are independent and can be imported in any order.

Direct import without a draft: set `CONNECTOR_VALIDATE_BEFORE_IMPORT` to `"false"` in `compose.yaml`, then `make up`.

### 2.4 Maintenance

| Task | Procedure |
|---|---|
| ATT&CK release | Set `MITRE_ATTACK_VERSION` in `.env`, then `make attack`. |
| Upgrade of OpenCTI | Back up. Change the four `opencti/*` image tags together in `compose.yaml`: platform, worker and both connectors share one version. Then `make check`, `make up`. |
| Backup | `make stop`. Copy the four volumes (section 3.5) and `secrets/opencti.env`. `make up`. |
| Rotation of a secret | Edit `secrets/opencti.env`, then `make up`. `OPENCTI_ENCRYPTION_KEY` must not change once data exists. |
| LAN access | Copy `compose.lan.example.yaml` to `compose.override.yaml` with the address of the host, then `make up`. For generated links that use this address, also set `OPENCTI_BASE_URL` in `.env`. |

### 2.5 Troubleshooting

`make ps` and `make logs` are the starting point.

| Symptom | Cause and remedy |
|---|---|
| All services restart together; the platform logs `ECONNREFUSED` or `no_shard_available_action_exception` | The host restarted or ran out of memory. Check `uptime` and the kernel log before the stack. |
| Login fails; the platform logs `OOM command not allowed when used memory > 'maxmemory'` | Redis is full. Its `maxmemory` is 512 MB and `REDIS__TRIMMING` limits the stream to 50 000 entries: check `redis-cli INFO memory` in `opencti-redis`. |
| The platform restarts with `app:encryption_key configuration is missing` | `OPENCTI_ENCRYPTION_KEY` is absent from a secrets file created by an older version. Add `OPENCTI_ENCRYPTION_KEY=$(openssl rand -base64 32)`. |
| The ATT&CK object count stays low | The worker is processing about 25 000 bundles: `make queues`. |
| An uploaded file is listed under Data > Import and the knowledge base is unchanged | Expected: the content is in a draft that awaits approval. |
| An uploaded file stays pending and no draft appears | `connector-import-file-stix` is not running: `make ps`, `make logs`. |
| `Can not move to a draft that is not in an open state` directly after an approval | Front-end defect of version 7.260914.0. The approval was applied. |

## 3. Design

### 3.1 Services

One Compose project of 8 services. Only the platform publishes a port; the others are reachable on the internal
Docker network only.

| Service | Image | Role | Memory limit |
|---|---|---|---|
| `opencti-platform` | `opencti/platform` | API and web interface, port 8080 | 3 GB |
| `opencti-worker` | `opencti/worker` | writes the queued bundles to the knowledge base | 384 MB |
| `connector-mitre` | `opencti/connector-mitre` | imports one ATT&CK release at start, then every 7 days | 512 MB |
| `connector-import-file-stix` | `opencti/connector-import-file-stix` | turns an uploaded STIX file into a draft; no outbound connection | 512 MB |
| `opencti-elasticsearch` | `elasticsearch` | storage and search of the knowledge base | 3.5 GB |
| `opencti-redis` | `redis` | event stream and cache | 768 MB |
| `opencti-rabbitmq` | `rabbitmq` | queues between the connectors and the worker | 768 MB |
| `opencti-minio` | `pgsty/silo` | S3 storage of uploaded files | 512 MB |

The S3 storage is [Silo](https://github.com/pgsty/silo), a maintained fork of MinIO. The service keeps the name
`minio`.

### 3.2 Import flow

```
uploaded STIX file ─▶ connector-import-file-stix ─▶ draft ─▶ approval ─┐
                                                                        ├─▶ rabbitmq ─▶ opencti-worker ─▶ knowledge base
ATT&CK release ─────▶ connector-mitre ──────────────────────────────────┘
```

The ATT&CK release is a tag of `mitre-attack/attack-stix-data`, set by `MITRE_ATTACK_VERSION`, so that the dataset is
reproducible. Bundles imported through a draft are written only after approval.

### 3.3 Files

| Path | Content | In git |
|---|---|---|
| `compose.yaml` | services, images, limits | yes |
| `Makefile` | operator commands | yes |
| `.env.example`, `.env` | settings, no secret | example only |
| `secrets/opencti.env` | admin account and token, encryption key, S3 and RabbitMQ accounts, connector identifiers; mode 600 | no |
| `secrets/analyst.env` | API token of the read-only account `analyst`; mode 600 | no |
| `scripts/generate_env.py` | creates the secrets file; called by `make env` | yes |
| `scripts/analyst_key.py` | creates the read-only account and its token; called by `make analyst-key` | yes |
| `compose.lan.example.yaml` | optional binding on one LAN address | yes |

### 3.4 Settings

The settings are in `.env`. None is a secret.

| Variable | Default | Meaning |
|---|---|---|
| `STACK_NAME` | `somesota-opencti` | Compose project name. It names the containers and the volumes: a new value starts an empty stack. |
| `OPENCTI_BIND_ADDRESS`, `OPENCTI_PORT` | `127.0.0.1`, `8080` | address and port of the platform on the host |
| `OPENCTI_BASE_URL` | `http://127.0.0.1:8080` | URL that OpenCTI writes in the absolute links it generates: notification emails, SSO callbacks, the TAXII root, links to files. Login, the API and the tokens work at any address. |
| `ELASTIC_MEMORY_GB` | `2` | Elasticsearch heap in GB. The container limit is 3.5 GB: a higher heap requires a higher `mem_limit`. |
| `MITRE_ATTACK_VERSION` | `v20.1` | ATT&CK release imported by `connector-mitre` |

API clients authenticate with a token. `OPENCTI_ADMIN_TOKEN` in the secrets file is the administrator's, used by the
worker and the connectors. A client that only reads uses the token of the account `analyst` (`secrets/analyst.env`).
An investigation is private to its author: that account reads one only after it was shared with the group
`Analysts (read only)`.

### 3.5 Data

| Volume | Content |
|---|---|
| `<STACK_NAME>_esdata` | the knowledge base |
| `<STACK_NAME>_s3data` | uploaded files |
| `<STACK_NAME>_amqpdata` | queued messages |
| `<STACK_NAME>_redisdata` | event stream |

A backup consists of the four volumes and `secrets/opencti.env`, copied while the stack is stopped. The encryption
key of the secrets file is required to read the data again.

### 3.6 Security

- **Loopback binding.** The platform listens on `127.0.0.1`, in plain HTTP. `compose.lan.example.yaml` adds one LAN
  address. Wider exposure requires a reverse proxy with TLS. Binding `0.0.0.0` is not supported.
- **Elasticsearch.** Its security features are disabled because it is reachable on the internal Docker network
  only. Its port must not be published.
- **Containers.** Every service runs with all capabilities dropped, a few added back where the image requires them,
  with `no-new-privileges`, a memory limit and log rotation. Root filesystems are writable: the upstream images
  write to their own paths.
- **Secrets.** The secrets file feeds `${...}` values of `compose.yaml`, so `docker compose config` prints them. Its
  output must not be shared.
- **Outbound connections.** Image pulls, and the ATT&CK download by `connector-mitre`. The STIX import connector
  makes none.
