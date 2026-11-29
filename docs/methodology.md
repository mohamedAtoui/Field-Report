# Evidence and version matching

## Source identification

A call is attributed only when its receiver resolves to a configured library.
Imports, constructor assignments, selected type annotations and factory returns
are supported. Bindings are file-level, not a complete Python name-resolution or
type system. Conflicting bindings become unknown. Inline constructor chains and
dynamic dispatch can be missed. Extraction never imports the scanned library.

Reference labels are explicit `(source line, canonical symbol)` pairs in
`tests/fixtures/extraction/labels.json`, authored alongside small synthetic Python
files. `python -m usage.evaluate` reports exact matches, extras, misses, parser
failures and source checksums. These cases document behaviour and a known miss;
they are not a substitute for an independently labelled real-world corpus. No
independent human annotation has been collected in this change.

## Documentation versions

```json
{
  "package": "sample-sdk",
  "source_repo": "owner/library",
  "import_names": ["sample_sdk"],
  "package_version": "1.2.3",
  "docs_ref": "v1.2.3"
}
```

Choose the tag or commit that actually documents the target release. The tool
resolves it to a commit, reads documentation from that snapshot, and records it.
Consumers are included only when an exact pin matches `package_version`. Supported
sources are project dependencies in `pyproject.toml`, root `requirements.txt`,
`requirements/*.txt` and `uv.lock`. Ranges, wildcards and conflicting versions are
unknown. A declared pin does not prove the runtime installation used it.

Run `fetch` again after adding version matching, then `read`, `canon`, `compare`
and `report`. Use a separate `--db` per package/version. Without `package_version`,
the report remains exploratory and warns that version differences can explain
apparent documentation gaps. The tool does not automatically align multiple
library releases or infer that HEAD documents an older release.

## Report interpretation

Argument comparisons use names, not literal values. Captured examples are not
an authoritative signature specification: a missing example is labelled a gap in
the captured examples, never an invalid API call. Documentation extraction may
itself miss an example. No severity ranking is assigned.

New call-site links use the analysed repository commit and file-level line number.
Documentation snippets retain their source-file offsets. Blame's introducing
commit is separate and is not used as the snapshot for source links.

The checked-in sample replays an existing scan. Its documentation revision,
snippet offsets and dependency versions were not recorded historically, so those
are marked unknown and documentation permalinks are omitted. No missing historical
revision was reconstructed or guessed. Literal argument values are removed from
the saved sample; all argument names and aggregate counts are retained.
