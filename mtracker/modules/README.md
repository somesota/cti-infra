# modules/

The default content folder of the stack (`MODULES_DIR`, in `.env`): your tracker modules, one folder per malware
family. The web interface and the tracker mount it read-only. `make modules` creates the `__init__.py` below when
it is missing; the stack starts with no module and can track nothing until you write one.

```
modules/
├── __init__.py              trackers = {"<family>": <ModuleClass>, ...}
└── <family>/
    ├── __init__.py          empty
    └── <family>.py          the module: a subclass of mtracker.bot.BotModule
```

`../lab/modules/` is a working example. After a change run `make reload-modules`. A module is code that speaks
to a C2 server: review it before you place it here ([README](../README.md), section 2.3).

Nothing in this folder is committed. To keep your modules elsewhere, set `MODULES_DIR` to that path in `.env`.
