# config-extractor (`karton-config-extractor`)

One file, `karton_config_extractor.py`, around
[configextractor-py](https://github.com/CybercentreCanada/configextractor-py) 1.2.0. The library does the work; the
file turns its results into Karton tasks. One service, `karton-config-extractor`, one image,
`somesota/karton-config-extractor` (with upx and innoextract for the unpackers). The modules are mounted read-only
from `MODULES_DIR/extractors/<LAB_ORG>`.

Modules are [MACO](https://github.com/CybercentreCanada/Maco) classes. A module can extract a configuration, unpack
children, or both: the service has no role and handles each result by what it contains.

| The model holds | The service sends |
|---|---|
| a field other than `family` and `binaries` | one config object |
| `binaries` | each one as a new raw sample (a child) |
| `other.parent_tags`, `other.child_tags` | the tags on the sample, on the children |

Everything is static: a module reads the bytes of the file; nothing is ever run.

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

- **Configuration.** The MACO model, without its `binaries`, is stored as a config whose family is
  `CONFIG_EXTRACTOR_FAMILY_PREFIX` + the class `family` (`config:VidarStealer`). Bytes become
  `{"__bytes_hex__": "<hex>"}`. The config is attached to the file the module read. No config is sent for a model
  with nothing but `family`, or with nothing but `family` and an unpacker's verdict: an `other` that has the key
  `unpacker`, `parent_tags` or `child_tags`.
- **Unpacking.** Each of the model's `binaries` goes back as a raw sample with its parent, `extraction_level` + 1
  and `unpack_chain`. `other.parent_tags` are set on the sample and `other.child_tags` on the children. An empty
  child, or one equal to an ancestor, is not sent.
- **Depth limit.** For a sample at `UNPACKER_MAX_DEPTH`, or already in its own chain, the modules still run and a
  config is still sent, but no child and no tag.

## Constraints

- **A module that cannot be loaded stops the service.** The library refuses to start on an import error or a bad YARA
  rule. `make reload-modules` then fails and prints the error. Fix or remove the module.
- **Every start needs the package index.** The library installs each folder's requirements at each start. The download
  cache is kept in the `/work` volume, so it takes about 20 seconds for 27 modules. The service is on the `egress`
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
| `CONFIG_EXTRACTOR_DIRS` | `/extractors/somesota` | module roots in the container, `:` separated |
| `CONFIG_EXTRACTOR_WORK_DIR` | `/work` | writable folder for the copy of the modules and their environments |
| `CONFIG_EXTRACTOR_FAMILY_PREFIX` | `config:` | prefix of the config family; empty = no prefix |
| `CONFIG_EXTRACTOR_PARSER_TIMEOUT_SECONDS` | 30 (300 in compose, for the unpackers) | per module and per sample |
| `MAX_SAMPLE_MB` | 100 | a larger sample is skipped; `compose.yaml` sets it from `MAX_SAMPLE_MB` in `.env` (1000) |
| `UNPACKER_MAX_DEPTH` | 3 | no child of a sample at this depth |
| `UV_CACHE_DIR`, `UV_OVERRIDE` | set in compose and in the image | read by `uv` |
| `CONFIG_EXTRACTOR_RESOLVE_DEAD_DROPS`, `UNPACKER_<NAME>_<LIMIT>` | | read by the modules, not by the service |

## Commands

From `cti-infra/mwdb`:

| Command | Action |
|---|---|
| `make build` | build the image |
| `make test` | run `tests/test_service.py` in the image: 14 tests on synthetic modules and inputs (needs the package index) |
| `make reload-modules` | recreate the service, wait until its modules are loaded, list them |
| `make logs` | last lines of the service |

The service is healthy once its modules are loaded. With empty module folders it starts and skips every task.

`tests/e2e/` holds a throwaway module and a compose override to check the whole chain on a running stack, with a
harmless file that contains `LAB-E2E-CONFIG-TEST`.
