# Lab Karton services

Source of the four services built by this stack, in three build folders. Each service is a Karton wrapper around an
independent tool: it receives tasks from `karton-classifier`, reads the sample as bytes, and sends a task that `karton-mwdb-reporter`
writes to MWDB. The stack is documented in [../README.md](../README.md).

## 1. Services

| Folder | Service | Image | Documentation |
|---|---|---|---|
| `fingerprint/` | `karton-fingerprint` | `somesota/karton-fingerprint` | [README](fingerprint/README.md) |
| `yara/` | `karton-yara` | `somesota/karton-yara` | [README](yara/README.md) |
| `config-extractor/` | `karton-config-extractor` (build target `extractor`) | `somesota/karton-config-extractor` | [README](config-extractor/README.md) |
| `config-extractor/` | `karton-unpacker` (build target `unpacker`) | `somesota/karton-unpacker` | [README](config-extractor/README.md) |

The image tags are defined in `../compose.yaml` only.

## 2. Commands

All commands run from `cti-infra/mwdb`.

### 2.1 Build and test

| Target | Action |
|---|---|
| `make lint` | Checks the Python code with ruff: lint rules and formatting. `make lint FIX=1` applies the fixes. Requires [uv](https://docs.astral.sh/uv/). |
| `make lock` | Rewrites the `uv.lock` of each service from its `pyproject.toml`. Requires uv. |
| `make build` | Builds the four images. |
| `make test` | Runs the three test suites inside their images. The tests of `config-extractor/` need the package index; the others run without network. |
| `make up-workers` | Recreates the services whose image or configuration changed. |
| `make ps` | Prints the state of every service. |

### 2.2 Change to a service

1. Edit the tool or the wrapper, and the tests.
2. Bump the image tag of the service in `compose.yaml`.
3. `make lint`, `make build`, `make test`.
4. `make up-workers`, `make ps`: every service is healthy.

### 2.3 Dependency upgrade

1. Change the version in the `dependencies` of the `pyproject.toml` that declares it: the tool's in `src/` for a
   dependency of the tool, the service's for `karton-core`.
2. `make lock`: uv resolves the dependencies and rewrites `uv.lock`. Packages that still satisfy the constraints keep
   their locked version.
3. Apply the procedure of section 2.2.

`uv lock --upgrade --project services/<folder>` moves every transitive dependency to its latest compatible version.

### 2.4 New service

1. Create a folder with the layout of section 3.2. `yara/` has the smallest Dockerfile and `pyproject.toml`.
2. Put the tool in `src/` as a project that works without Karton: its module, its `pyproject.toml`, its README.
3. At the root of the folder, write one Karton consumer, `karton_<name>.py`: its `filters`, and a `process` method
   that downloads the sample to `/tmp`, calls the tool and sends one task. The service's `pyproject.toml` declares
   `karton-core` and the tool as a local dependency.
4. Declare the service in `compose.yaml` under `<<: *karton-worker`, in the profile `reporter`, with a memory limit
   and a healthcheck.
5. For a new attribute, add its key to `ATTRIBUTES` in `../scripts/reporter_key.py`: MWDB refuses an attribute
   without a definition.
6. Add the folder to `SERVICES` and its tests to the `test` target of the Makefile, and the service to the tables of
   sections 1 and 3.1.

## 3. Design

### 3.1 Karton tasks

Karton routes a task by its headers. The four services consume `type=sample, stage=recognized`.

| Service | Additional headers required | Task sent |
|---|---|---|
| `karton-fingerprint` | `kind` = `runnable` or `dump` | `type=sample, stage=analyzed`; payload `attributes`: `imphash`, `authentihash`, `richhash`, `richpvhash`, `tlsh`, `pe_sections` |
| `karton-yara` | `kind` = `runnable`, `dump`, `document` or `script` | `type=sample, stage=analyzed`; payload `attributes`: `yara_matches` |
| `karton-config-extractor` | `kind=runnable`, `platform` = `win32` or `win64` | `type=config, family=config:<Family>`; payload `config`, `sample`, `parent` |
| `karton-unpacker` | `kind=runnable`, `platform` = `win32` or `win64` | `type=sample, stage=analyzed` with payload `tags`; per child, `type=sample, kind=raw` with payload `sample`, `parent`, `extraction_level`, `unpack_chain`, `tags` |

A child sent as `kind=raw` returns to the classifier and is processed like an upload. `extraction_level` and
`unpack_chain` prevent loops.

### 3.2 Layout of a build folder

A service is a Karton wrapper, at the root of its folder, around a tool that does not depend on Karton. `src/` exists
only where the tool lives in this repository: in `fingerprint/` and `yara/` it is an independent project, installed
into the image as a package. The tool of `config-extractor/` is `configextractor-py`, installed from the package
index, so that folder has no `src/`.

| Path | Content |
|---|---|
| `src/` | `fingerprint/` and `yara/` only. The tool: its module, its own `pyproject.toml` (dependencies, command line) and its README. Usable and installable without the rest of the folder. |
| `karton_<name>.py` | The Karton wrapper, copied to `/app` in the image. It imports the tool. |
| `Dockerfile` | The build. A `build` stage installs `uv.lock` into `/opt/venv` with `uv sync --frozen`: Karton, the tool and its dependencies. The final image receives `/opt/venv` and the wrapper. The folder is the whole build context: no file outside it is read. |
| `pyproject.toml` | Project file of the Karton service: `karton-core`, the tool of `src/` as a local path dependency, ruff as development dependency, ruff settings. |
| `uv.lock` | Version and hash of every package, direct and transitive, written by uv. The image is installed from it. |
| `tests/` | Tests on synthetic inputs, run inside the image. No sample, no real rule or module. |
| `README.md` | Function, settings and troubleshooting of the service. |

`config-extractor/` also holds `module-requirements.txt` and `module-overrides.txt`, copied to `/app` with the
wrapper: the service and `uv` read them at run time for the environments of the modules.

### 3.3 Common properties

- **Static analysis only.** A service reads the bytes of a sample. No service runs a sample. `karton-unpacker` calls
  `upx -d` and `innoextract`, which decompress into a `noexec` tmpfs.
- **Same confinement** (`x-karton-worker` in `compose.yaml`): uid 65534, read-only root filesystem, all capabilities
  dropped, `no-new-privileges`, a network without a route to the outside. `karton-config-extractor` and
  `karton-unpacker` are also attached to the `egress` network, to install the dependencies of their modules.
- **No content in the images.** Rules and modules are read from `MODULES_DIR`, mounted read-only. A new rule or
  module requires no rebuild: `make yara` or `make reload-modules`.
- **Fault isolation per sample.** A sample that cannot be processed is logged and skipped; the service keeps running.
- **Pinned builds.** Base image and uv image by digest; Python packages by exact version and hash in `uv.lock`.

### 3.4 Code conventions

The conventions are enforced by `make lint`. Each `pyproject.toml` holds the same ruff settings and pins ruff in its
`dev` group, which the images do not install. Editors that support ruff read these settings.

| Convention | Rule |
|---|---|
| Python version | 3.12, the version of the images: built-in generic types (`list[str]`, `str \| None`), no `typing.List` |
| Line length | 120 characters |
| Formatting | `ruff format`: no manual alignment |
| Lint rules | pycodestyle (`E`, `W`), pyflakes (`F`), import order (`I`), bugbear (`B`), pyupgrade (`UP`), simplify (`SIM`) |
| File header | One or two comment lines that state the purpose of the file. No module docstring: the documentation of a service is its README |
| Docstrings | One line on a function whose name does not state its contract; none otherwise |
| Logging | `%s` arguments, no f-string, so that a message is formatted only when it is emitted |
| Structure | One Karton consumer per service in `karton_<name>.py`; analysis logic in the tool, which has no Karton import |
| Version field | `version` in `pyproject.toml` is not used: the version of a service is its image tag in `compose.yaml` |
| Scope of the linter | the tool, the wrapper and `tests/` of each folder. The module fixtures of `config-extractor/tests/` are excluded |
