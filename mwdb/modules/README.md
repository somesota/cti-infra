# modules/

The default content folder of the stack (`MODULES_DIR`, in `.env`). The triage services mount it
read-only. It starts empty: MWDB works, and uploads get fingerprints only.

```
modules/
├── yara/<LAB_ORG>/          your YARA rules; add public rule sets as other folders of yara/
├── extractors/<LAB_ORG>/    your configuration extractors (MACO), one folder per family
└── unpackers/<LAB_ORG>/     your unpackers (MACO), one folder per family
```

`make modules` creates these folders; `make up-workers` and `make yara` call it. After adding a
rule run `make yara`, after adding an extractor or an unpacker run `make reload-modules`.

Nothing in this folder is committed. To keep your content elsewhere, for example in a cti-team
workspace, set `MODULES_DIR` to that path in `.env`.
