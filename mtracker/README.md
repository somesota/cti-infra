# mtracker stack

[mtracker](https://github.com/CERT-Polska/mtracker) (CERT Polska) speaks to the C2 server of a malware
configuration stored in MWDB and uploads what the C2 sends back. This stack runs it **by hand only**: the upstream
scheduler is not installed, the worker that contacts C2 servers is off by default, and nothing watches MWDB.
A run starts when you type `make run`, for one bot, once.

This is the only stack of the repository that contacts live malicious infrastructure. It is optional and needs the
MWDB stack ([`../mwdb/`](../mwdb/README.md)).

## 1. Quick start

Requirements: Docker Engine with Compose v2, GNU make, Python 3 (standard library only), about 1 GB of memory, and
the MWDB stack running on the same host.

```bash
make lab-test     # optional, needs neither MWDB nor a proxy: proves the chain with a local fake C2
make install
```

The web interface is then served at `http://127.0.0.1:8082`. It has no login. `make install` creates the settings
and the secrets, builds the image and starts five services. It can be run again after a failure: no step overwrites
an existing file or volume.

A new installation can track nothing yet. Three things are yours to add, in this order:

| What | Where | Then | Section |
|---|---|---|---|
| The API key of an MWDB user for mtracker | `secrets/mwdb.env` | `make up` | 2.1 |
| At least one SOCKS5 proxy | `secrets/proxies.env` | `make proxies` | 2.2 |
| One module per malware family | `modules/` | `make reload-modules` | 2.3 |

`make check` reports which of the first two are missing.

## 2. Commands

All commands run from this folder. `make` without argument lists them.

### 2.1 MWDB key

Create a user for mtracker in MWDB (Settings > Access control), not an administrator, with these capabilities:
`access_all_objects`, `adding_files`, `adding_configs`, `adding_blobs`, `adding_parents`, `adding_tags`,
`adding_comments`, and `adding_all_attributes` if your modules set attributes. Create an API key for it and write
it in `secrets/mwdb.env`:

```
MWDB_TOKEN=<the key>
```

Then run `make up`. The key goes to the web interface and the reporter. The tracker never receives it.

### 2.2 Proxies

The tracker has no route to the outside. Its only way out is the gate, which forwards to the SOCKS5 proxies of
`secrets/proxies.env` and to nothing else. One line per proxy:

```
PROXY_PL=198.51.100.7:1080
PROXY_DE='username:password@proxy.example:1080'
```

The two letters are the country mtracker shows for the proxy. Then run `make proxies`: it restarts the gate, loads
the list into mtracker and prints it. mtracker creates **one bot per country** for each configuration you register:
start with one line. Without a proxy, no configuration can be registered and no run can leave.

### 2.3 Modules

mtracker ships no module: a module is the code that speaks the protocol of one family. `modules/` is the content
folder ([modules/README.md](modules/README.md)); [`lab/modules/`](lab/modules/labdummy/labdummy.py) is a working
example. After a change run `make reload-modules`: it restarts the web interface and lists the modules.

| Rule | Reason |
|---|---|
| The key in `trackers` and `FAMILY` in the class are the family of the configuration in MWDB, without its prefix, case ignored: `vidarstealer` for `config:VidarStealer` | The stack finds the module with the MWDB family; the configuration needs no field `"type"`. The prefix is `CONFIG_FAMILY_PREFIX` in `.env`. Two keys that differ only by case match nothing. |
| A configuration that has a field `"type"` names the same module with it | Upstream runs the module named by `"type"`. `make track` refuses a configuration where the family and `"type"` name two modules. |
| The MWDB type of the configuration is `static` | mtracker refuses the others. |
| Every connection uses `self.proxy_dict` (or `self.used_proxy`) | The tracker has no other route: a direct connection fails. |
| `run()` returns `BotResult.WORKING` without `CONTINUE` | One C2 per run: the run stops at the first C2 that answers. |
| The module reads what the C2 sends and executes none of it | A module is a bot that only listens. |
| Python packages a module imports are pinned in `services/mtracker/module-requirements.txt`, then `make build` and `make up` | The tracker cannot reach a package index. |

A module is code that speaks to a hostile server: review it before you place it in the content folder.

### 2.4 Running

| Command | Contacts a C2 | Action |
|---|---|---|
| `make track CONFIG=<hash>` | no | Checks a configuration of MWDB against the rules of section 2.3, then registers it: one tracker, one bot per proxy country. |
| `make bots` | no | Lists the bots and their state. |
| `make run BOT=<bot>` | **yes, once** | Removes the runs that wait, queues one run of this bot, starts the tracker for that run only, then prints the state of the bot, the log of the run and the results uploaded to MWDB. |
| `make fetch CONFIG=<hash> PROXY=<cc>` | **yes, once** | Runs the module on a configuration of MWDB without tracker or bot. Prints what the C2 sent and saves nothing: for the development of a module. |
| `make arm` | when you click | Removes the runs that wait, then starts the tracker: a click on **rerun** in the web interface now executes. |
| `make disarm` | no | Stops the tracker and removes the runs that wait. A run in progress is cut after 10 seconds and its results are lost. |

While the tracker is off, **rerun** in the web interface only queues a run. That run never executes: `make run`,
`make arm` and `make disarm` all remove the waiting runs first. The tracker is never started by `make up`, by a
reboot or by a restart of Docker. `make ps` shows whether it is armed.

The results of a run are children of the tracked configuration in MWDB. The MWDB pipeline analyses them like any
upload; that analysis is static and starts no run here.

### 2.5 Operation

| Target | Action |
|---|---|
| `make install` | Full setup: settings, secrets, image, start, state. |
| `make env` | Creates `.env` from `.env.example` and the secret files. Existing files are kept. |
| `make check` | Validates the compose file with the current settings; reports a missing MWDB network, key or proxy. |
| `make build` | Builds the image. |
| `make up` | Starts the web interface, the reporter and the gate. The tracker stays off. |
| `make ps`, `make logs` | State of every service and of the tracker; last log lines. |
| `make stop` | Stops the containers, the tracker included. The volumes are kept. |
| `make test` | Runs the tests of the image inside it, without network. |
| `make lab-test` | Section 3.4. |

No target removes a volume of the stack.

### 2.6 Troubleshooting

| Symptom | Action |
|---|---|
| `make check`: the Docker network does not exist | Start the MWDB stack (`make -C ../mwdb up`), or set `MWDB_NETWORK` in `.env` to `<STACK_NAME of mwdb/.env>_default`. |
| `make track`: MWDB did not answer the request | The key of `secrets/mwdb.env` is missing or wrong, or MWDB is stopped. After a change of the key: `make up`. |
| `make track`: no module for its family | No key of `trackers` is the family of the configuration without its prefix (section 2.3), or `make reload-modules` was not run. |
| `make track`: the field `"type"` differs from the family | The configuration names another module than its MWDB family does: its extractor must write `"type"` with the family, or no `"type"`. |
| `make track` or the web interface: no proxies configured | `secrets/proxies.env` has no proxy, or `make proxies` was not run. |
| A bot is `crashed` after `make run` | The log printed by `make run` holds the error: a module error, or the upload to MWDB was refused (key, capabilities). |
| A bot stays `inprogress` | Its run was cut (`make disarm`, timeout). `make run BOT=<bot>` starts a new one. |
| The gate restarts | `make logs`: a line of `secrets/proxies.env` is not `host:port` or `username:password@host:port`. |

## 3. Design

### 3.1 What starts a run

```
automatic   upload -> MWDB -> fingerprints, YARA, unpacking, configuration      (mwdb stack, stops here)
by hand     make track CONFIG=...  ->  make run BOT=...  ->  results in MWDB    (this stack)
```

| Upstream behaviour | Here |
|---|---|
| The scheduler runs every bot when it is created, then every 12 hours | The scheduler is not installed. The "next execution" date of the web interface is read by nothing. |
| One worker runs the modules and uploads the results | Two services: the tracker (modules, off by default) and the reporter (uploads, always on). |
| The web interface asks a worker for the module list at start, and waits | The web interface reads the content folder itself, so it starts while the tracker is off. |
| A module may install its dependencies at start | They are in the image: the tracker has no package index. |

### 3.2 Services

| Service | Role | Networks |
|---|---|---|
| `mtracker-web` | Web interface and API (upstream). Queues runs, never executes one. | `internal`, MWDB |
| `mtracker-reporter` | Uploads to MWDB what a run returned. Loads no module. | `internal`, MWDB |
| `mtracker-tracker` | Runs the modules: the only service that contacts a C2. Profile `armed`, restart policy `no`, no MWDB key. | `internal` |
| `mtracker-gate` | One port per proxy of the proxy file, forwarded byte for byte to that proxy. The only service with egress. Also serves the proxy list mtracker reads. | `internal`, `egress`, `lab` |
| `mtracker-postgres`, `mtracker-redis` | State of mtracker; queue of the runs that wait (not persistent). | `internal` |
| `mtracker-migrate` | Applies the missing upstream SQL migrations at each start, then exits. | `internal` |
| `mtracker-lab-socks`, `mtracker-lab-c2` | Local SOCKS5 proxy and fake C2 of `make lab-test` (profile `lab`). | `lab` |

`internal` and `lab` have no route to the outside. All services but PostgreSQL and Redis run the same image,
`somesota/mtracker`, as a non-root user with a read-only root filesystem and no capability.

### 3.3 Files

```
mtracker/
├── compose.yaml, compose.lan.example.yaml, .env.example, Makefile
├── scripts/              generate_env.py, check.sh, ensure-modules.sh, lab-test.sh
├── secrets/              db.env, mwdb.env, proxies.env (mode 600, never committed)
├── modules/              default content folder: your modules (never committed)
├── lab/                  dummy module, configuration and proxy file of make lab-test
└── services/mtracker/    Dockerfile, src/lab_mtracker (entry point of the image), tests/,
                          module-requirements.txt, requirements-extra.txt
```

The image holds upstream mtracker at one commit, pinned with the SHA-256 of its source archive in the Dockerfile.
No upstream file is modified: `src/lab_mtracker` starts the upstream code in the roles of section 3.2.

### 3.4 Lab test

`make lab-test` starts the gate, a local SOCKS5 proxy and a fake C2 in a separate Compose project, and checks:

1. the dummy module reaches the fake C2 through the gate and the proxy, and returns what the C2 sent;
2. the tracker cannot connect to the fake C2 directly;
3. the tracker cannot connect to the internet.

It needs neither MWDB nor a real proxy, contacts no real server, and removes its project at the end. It does not
cover the upload of results to MWDB.

### 3.5 Settings

`.env` (no secret):

| Setting | Default | Meaning |
|---|---|---|
| `STACK_NAME` | `somesota-mtracker` | Compose project name: containers and volumes. |
| `MTRACKER_BIND_ADDRESS`, `MTRACKER_WEB_PORT` | `127.0.0.1`, `8082` | Where the web interface listens. |
| `MWDB_URL` | `http://127.0.0.1:8081` | MWDB in your browser, for the links of the web interface. |
| `MWDB_NETWORK` | `somesota-mwdb_default` | Docker network of the MWDB stack. |
| `MWDB_API_URL` | `http://mwdb:8080/api` | MWDB API on that network. |
| `MODULES_DIR` | `./modules` | Content folder. |
| `PROXIES_FILE` | `./secrets/proxies.env` | Proxy file. |
| `TASK_TIMEOUT` | `900` | Longest duration of one run, in seconds. |

### 3.6 Security

- **Runs.** No service starts a run by itself. The tracker is off after `make up`, after a reboot and after a
  restart of Docker.
- **Network of the tracker.** It can reach PostgreSQL, Redis and the gate. The gate forwards to the proxies of the
  proxy file only. A C2 therefore sees the address of the proxy, never yours, as long as the proxy is not on your
  own address.
- **Keys.** The tracker holds no MWDB key. The proxy credentials are known to the gate and, through its list, to
  the services of the `internal` network.
- **Web interface.** No login, no TLS, published on loopback. `compose.lan.example.yaml` adds one LAN address:
  whoever reaches it can queue runs, which execute only while the tracker is armed.
- **MWDB network.** The web interface and the reporter join the network of the MWDB stack, which has a route to
  the outside. They run no module method.
- **Dependencies.** Upstream pins its Python packages by version, without hash.
- **Law and conduct.** A run connects to a server operated by criminals, as a bot would. Check what your
  jurisdiction and your employer allow before the first run against a real C2.

### 3.7 Data

| Volume | Content |
|---|---|
| `mtracker_postgres_data` | Trackers, bots, tasks, index of the results, proxy list. |
| `mtracker_logs` | One log file per run. |

The results themselves are in MWDB. Redis keeps nothing across a restart: a run that waits is lost, by design.
