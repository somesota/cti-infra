# config-extractor (`karton-config-extractor` and `karton-unpacker`)

One file, `karton_config_extractor.py`, around
[configextractor-py](https://github.com/CybercentreCanada/configextractor-py) 1.2.0. The library does the work; the
file turns its results into Karton tasks. One Dockerfile, two services:

| Service | Image (build target) | `ROLE` | Modules (mounted read-only) | Sends |
|---|---|---|---|---|
| `karton-config-extractor` | `somesota/karton-config-extractor` (`extractor`) | `extractor` | `MODULES_DIR/extractors/<LAB_ORG>` | one config object per result |
| `karton-unpacker` | `somesota/karton-unpacker` (`unpacker`: plus upx and innoextract) | `unpacker` | `MODULES_DIR/unpackers/<LAB_ORG>` | the module's tags on the sample, each child as a new raw sample |

Modules are [MACO](https://github.com/CybercentreCanada/Maco) classes. Everything is static: a module reads the bytes
of the file; nothing is ever run.

The image installs three direct dependencies from `pyproject.toml` and `uv.lock`: `karton-core`, `configextractor-py`
and `maco`. `uv`, which builds the module environments, is a dependency of the library. `module-requirements.txt`
and `module-overrides.txt` are not dependencies of the image: the service and `uv` read them at run time for the
environments of the modules.

## Operation

At start the service copies the module folders to `/work` (the library writes next to the modules) and hands the copy
to the library, which:

1. builds a virtual environment for each module folder from its `requirements.txt`, with `uv`. A folder without one
   gets the image's default list, `module-requirements.txt`;
2. imports the modules and compiles their YARA rules.

For each sample the library runs every module whose rule matches, in its environment, with a timeout.

- **Extractor role.** The result is the MACO model. It is stored as a config whose family is
  `CONFIG_EXTRACTOR_FAMILY_PREFIX` + the class `family` (`config:VidarStealer`). Bytes become
  `{"__bytes_hex__": "<hex>"}`. A model with nothing but `family` gives no config.
- **Unpacker role.** Each of the model's `binaries` goes back as a raw sample with its parent, `extraction_level` + 1
  and `unpack_chain`. `other.parent_tags` are set on the sample and `other.child_tags` on the children. A sample at
  `UNPACKER_MAX_DEPTH`, or already in its own chain, is skipped; an empty child, or one equal to an ancestor, is not
  sent.

## Constraints

- **A module that cannot be loaded stops the service.** The library refuses to start on an import error or a bad YARA
  rule. `make reload-modules` then fails and prints the error. Fix or remove the module.
- **Every start needs the package index.** The library installs each folder's requirements at each start. The download
  cache is kept in the `/work` volume, so it takes about 20 seconds for 27 modules. Both services are on the `egress`
  network for this.
- **`pefile` is forced to one version** in every environment (`module-overrides.txt`, through `UV_OVERRIDE`): malduck
  pins a 2019 pefile that the lab's modules cannot use.
- **Modules are trusted.** The service does not filter the tags a module emits, cap its children, or limit its memory
  beyond the container's `mem_limit`. A class without a `yara_rule` runs on every file.
- **A folder name must not contain its root's name** (root `acme`, folder `acmestealer`): the library then fails to
  import the module at run time.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `ROLE` | `extractor` | `extractor` or `unpacker` |
| `CONFIG_EXTRACTOR_DIRS` | `/extractors/somesota` | module roots in the container, `:` separated |
| `CONFIG_EXTRACTOR_WORK_DIR` | `/work` | writable folder for the copy of the modules and their environments |
| `CONFIG_EXTRACTOR_FAMILY_PREFIX` | `config:` | prefix of the config family; empty = no prefix |
| `CONFIG_EXTRACTOR_PARSER_TIMEOUT_SECONDS` | 30 | per module and per sample |
| `MAX_SAMPLE_MB` | 100 | a larger sample is skipped; set from `MWDB_MAX_UPLOAD_MB` |
| `UNPACKER_MAX_DEPTH` | 3 | unpacker role: no child of a sample at this depth |
| `UV_CACHE_DIR`, `UV_OVERRIDE` | set in compose and in the image | read by `uv` |
| `CONFIG_EXTRACTOR_RESOLVE_DEAD_DROPS`, `UNPACKER_<NAME>_<LIMIT>` | | read by the modules, not by the service |

## Commands

From `cti-infra/mwdb`:

| Command | Action |
|---|---|
| `make build` | build the two images |
| `make test` | run `tests/test_service.py` in the image: 11 tests on synthetic modules and inputs (needs the package index) |
| `make reload-modules` | recreate the two services, wait until their modules are loaded, list them |
| `make logs` | last lines of the services |

A service is healthy once its modules are loaded. With empty module folders it starts and skips every task.

`tests/e2e/` holds a throwaway module and a compose override to check the whole chain on a running stack, with a
harmless file that contains `LAB-E2E-CONFIG-TEST`.
