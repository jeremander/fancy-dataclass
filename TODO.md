<!-- markdownlint-disable MD034 -->

# TODO

## v0.13.0

- Have `dataclass_field_type` return broader type?
- `SQLDataclass`
  - Support relationships
    - Should they be explicit fields or no? How to exclude from `__init__`?

    ```python
    registry.map_imperatively(
        Child,
        child_table,
        properties={"parent": relationship("Parent", back_populates="children")},
    )
    ```

  - Full test coverage
  - Fully update docs
    - No more `register`
    - Primary key (default `_id`)
      - Note `autoincrement` is set to `auto` so an integer primary key (not a foreign key) gets this by default, link to docs
    - Relationships
- Field type resolution
  - Avoid `field.type` everywhere in favor of `get_type_hints`, to resolve forward refs?
  - Also cache `get_type_hints` call?
- Make field settings a `Mapping`, combinable with `|` to get more type safety for settings
  - Make the class and field settings types be more publicly available attributes on the dataclass type itself? Remove dunders?
- Documentation
  - Changelog
- Try `ty`?

## Future

- `alias` metadata field for dict conversion
  - Should this be bidirectional? Or separate fields for each direction? [pydantic](https://docs.pydantic.dev/latest/concepts/alias/) provides both.
  - https://github.com/jeremander/fancy-dataclass/issues/5
  - Simple approach would be to allow the value to be a list and have the first alias be "primary" (the one used for serialization), and have them be in descending priority order for consumption.
- `ValidatedDataclass`
  - Combine multiple validation errors into one error? Mode to toggle this behavior?
    - Custom error type to store multiple validation errors.
  - Custom validation functions per field, via `validator` metadata
    - Allow one or more validator functions (run left-to-right).
      - In this case, `validator` is not the best name. `validators` is OK (allowing either single function a list, or dict). Could also use `validate` to sidestep the plural issue, but now this collides with the existing `validate` flag...
    - Custom function will run *after* default validation. Can deactivate the default with a separate `default_validate` flag.
    - Helper class: `NamedValidator`? Generate consistent error message type.
  - `Annotated` validators?
    - Support `annotated_types`, custom predicates
    - Helper to get all annotations
  - Configs
    - Collection checking mode: `O1`, `Ologn`, `On` (default `On`)
      - Switch from `typeguard` to `beartype`? But it doesn't yet implement O(n) checking...
    - Flag to toggle respecting PEP 484 tower (default `True` for now, since `typeguard` does so)
    - Flag to decorate all methods with arg & return type-checking (default `False`)
      - Should have helper decorator to handle specific methods & functions, which will take priority
        - E.g. `validate` and `no_validate` (variants of the same decorator with options)
          - Decorator-level option to validate all args, and the return type.
        - Handle per-argument `Annotated` metadata to have specific arguments opt in/out of validation
      - Can use `typeguard` for simplicity, or try to emulate its inspection logic.
  - Allow all (or at least most) configs to be overridable at field level
- Field converters
  - https://github.com/jeremander/fancy-dataclass/issues/2
  - PEP 712 (`converter` argument for dataclass fields), was rejected
    - Can implement it by hooking `__post_init__` with `__init_subclass__`, using `object.__setattr__` to set fields to converted values (even for frozen dataclass)
    - Analogous to validation infrastructure for `ValidatedDataclass`.
    - Should this feature only be exposed for `ValidatedDataclass`? Or a separate subclass of `DataclassMixin`, e.g. `FieldConvertDataclass`?
      - Could be a separate mixin, but should probably be a parent of `ValidatedDataclass`.
  - Allow `Annotated` as an alternative to `field.metadata`
    - Already supporting this with `Doc` for some things like `argparse` help, but could somehow encompass all metadata?
  - Documentation
- Eventually deprecate `ArgparseDataclass` (`typing_extensions.deprecated` on class works)
- Eventually drop support for `pydantic` convention of setting field default to a `pydantic.Field`
- `PromptDataclass` to prompt user for each value type
  - Be able to supply validator functions
  - Specify behavior on error (bail or loop)
  - Ctrl-C to break out one level of loop
- `TabularDataclass`? CSV/TSV/parquet/feather
  - Simplest if single class can save/load all these file types
  - Convert to/from `pandas` `Series` and `DataFrame`?
    - If so, make `pandas` an optional dependency
    - Easy to implement conversion via `dict`, if we subclass `DictDataclass`
- `VersionedDataclass`
  - Helper functions for the following (only if deemed useful):
    - `get_version`: given name and version, gets the class
    - `get_versions`: given name, gets dict from version to class
    - `has_version`:
      - could be method on `VersionedDataclass` to get a specific version
      - or a function that takes a name and version and returns a bool
    - `get_version_registry`: return the global singleton registry
- `JSON5Dataclass`?
- `BinaryDataclass`?
- Tiered configs?
- Improve `mkdocs` documentation
  - Auto-generate per-field descriptions via PEP 727?
  - Auto-generate dataclass field docs?
- Automatic JSON schema generation (see `pydantic`)
  - Borrow/use: https://github.com/Peter554/dc_schema/tree/master?tab=MIT-1-ov-file#readme
    - Attribution?
- Helper function to retrieve either `default` or `default_factory` from a field (can use in `cli.py`/`sql.py`).
  - Awkward without a sentinel object (e.g. `sentinel` introduced in Py3.15)
- More test coverage
  - More complex examples
  - Cover more data types (dynamically generate dataclass types)
- Performance benchmarks
  - Identify bottlenecks and focus on those.
  - Memory usage & speed
  - Use __slots__? (can set this in dataclass options: does it break other things?)
- Optional dependencies
  - Allow `tomlkit` for now, make `sql` optional
  - May be overkill unless dependencies are heavy
  - Document this
