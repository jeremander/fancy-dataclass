# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project attempts to adhere to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

<!--
Types of changes:
    - Added
    - Changed
    - Deprecated
    - Removed
    - Fixed
    - Security
-->

## [Unreleased]

## [0.13.0]

High-level summary:

- **Significant breaking changes**, largely to settings field names.
- Several new mixin classes.
- Dropped support for Python 3.9.

### Added

- New `ValidatedDataclass` mixin to support automatic field type validation.
    - `typeguard` library is used for field type-checking by default.
- New `DocDataclass` mixin to retrieve class and field-level documentation strings.
    - `TOMLDataclass` now inherits from this.
- `CLIDataclass`
    - Homogeneous tuple field types are now supported (sets `nargs` to its length for the CLI argument).
    - `switch` field setting configures a boolean field as a yes/no switch.
- `SQLDataclass`
    - New class settings: `sql_table_name`, `sql_table_args`, `sql_auto_primary_key`, `sql_registry`.
    - New field settings: `sql_column_name`, `sql_column_type`, `sql_column_kwargs`, `sql_primary_key`, `sql_foreign_keys`, `sql_relationship`.
    - New class methods, `create_table`, `drop_table`, `create_all_tables`, and `drop_all_tables`, for performing these actions.
    - Support for `sqlalchemy` *relationships* via ordinary dataclass fields with the `sql_relationship` field setting set.
- `SubprocessDataclass`
    - `subproc_extra_args` class setting: lists specific extra arguments to provide to the subprocess command.
- Class and field settings are now `Mapping` types which can be unpacked via `**` and combined with `|` (assuming unique fields).
- All class and field settings types are available to import from top-level `fancy_dataclass` module.
- Set up performance benchmark testing for comparison of `DictDataclass` vs. other serialization frameworks, `pydantic` and `marshmallow`.
- Added more documentation.

### Changed

- Switched from `mkdocs` to `properdocs` for documentation.
- `CLIDataclass`
    - Renamed `default_help` field setting to `show_default`.
- `DictDataclass`
    - Now inherits from `ValidatedDataclass` (automatic field validation), as do `JSONDataclass` and `TOMLDataclass` (via `DictDataclass` parent).
    - Recognized keyword arguments to `to_dict` will override class settings; unrecognized ones will error.
- `SQLDataclass`
    - Class and field settings now start with `sql_` prefix to better avoid name collisions.
- `SubprocessDataclass`
    - Class and field settings now start with `subproc_` prefix to better avoid name collisions.
- Settings
    - Overhauled settings system to maintain separate class and field settings types for each base `DataclassMixin` in the case of multiple inheritance.
    - Concrete class and field settings subclasses are now frozen.
- Various performance improvements, particularly for dict/JSON serialization & deserialization.
- Misc. code refactoring, improved type annotations, etc.

### Deprecated

- `ArgparseDataclass` is now equivalent to `CLIDataclass` and will soon be deprecated.

### Removed

- `SQLDataclass` no longer uses special `register` decorator; instead, use a normal `dataclass` decorator and optionally provide a `sql_registry` in the class settings.
- `SubprocessDataclass.get_arg` method no longer has a `suppress_defaults` flag.
- Dropped Python 3.9 support.

### Fixed

- Improved handling of stringized field type annotations.

## [0.12.0]

2026-09-14

### Added

- `sql_type` field setting for `SQLDataclass` fields, allowing user to specify exact SQLAlchemy column type.

### Removed

- `DictDataclass`
    - Removed deprecated class settings, `flattened` and `strict`.

## [0.11.1]

2026-07-29

### Fixed

- Ensure `DictDataclass` can convert values whose types are Python 3.12 type aliases.
- Ensure `ConfigDataclass` can load from a file even if nested dataclasses do not inherit from `DictDataclass` ([#7]).

## [0.11.0]

2026-06-16

### Added

- `ArgparseDataclass`: can now use `Annotated`/`Doc` pattern (see [PEP 727](https://peps.python.org/pep-0727/)) as alternative means to specify `--help` text for dataclass fields.

### Removed

- Dropped support for Python 3.8.

## [0.10.2]

2026-02-09

### Fixed

- Minor bugs with multiple inheritance behavior.

## [0.10.1]

2025-08-25

### Fixed

- `TOMLDataclass`: ensure multi-line doc metadata gets rendered as multi-line comment.

## [0.10.0]

2025-07-20

### Added

- `DictDataclass`: new field-level `flatten` setting, which flattens only that particular field. This setting overrides the class-level `flatten` setting.
- `SubprocessDataclass`: several new field settings.
    - `subprocess_exclude`: if `True`, do not use this field in a subprocess call.
        - `ClassVar` fields are excluded by default but can be included by setting `subprocess_exclude=False`.
    - `subprocess_positional`: if `True`, make this a positional argument rather than an option.
    - `subprocess_flag`: if `False` and the field type is boolean, treat the field as a regular option rather than a flag.
    - `repeat_option_name`: if `True` and the field type is a list, repeat the argument for each list value.
        - Example: suppose the value of the `my_arg` field is `[value1, value2]`.
            - If `False` (default), generate `--my-arg value1 value2`
            - If `True`, generate `--my-arg value1 --my-arg value2`

### Changed

- `DictDataclass`
    - Renamed `flattened` class setting to `flatten` (deprecating `flattened`).
    - Renamed `strict` class setting to `allow_extra_fields` (deprecating `strict`).
    - Simplified internal implementation of `to_dict` and `from_dict` to avoid excessive type manipulation.
- `SubprocessDataclass`
    - (*Breaking*) Renamed `args` (listing argument names for a field) to `option_name` (a single argument name).
        If the field type is boolean, treats the option name as a flag.

### Removed

- Several no-longer-used helper functions in `fancy_dataclass.utils` such as `dataclass_type_map` and `safe_dict_insert`.
- Unused `DictConvertible` mixin class (since its only subclass was `DictDataclass`).

## [0.9.0]

2025-05-17

### Added

- `VersionedDataclass`
    - Mixin class for providing a `version` class attribute to mark the version of the class itself.
    - The version can be an integer, SemVer string, or integer tuple.
    - Also have a `version` decorator to extend an arbitrary dataclass type to a `VersionedDataclass` with the supplied version.
    - Provides a `migrate` method to migrate from one version of a class to another.
- `prog` field to `ArgparseDataclassSettings` to specify program name, e.g. when using `--version` argument. By default, the program name will appear with the version if the `prog` field is set, otherwise only the version will appear.

### Removed

- Built documentation pages will no longer appear in `fancy_dataclass.docs` package ([#4]).

## [0.8.3]

2025-04-27

### Added

- `DictDataclass`
    - `alias` field setting sets an alternate key for converting both to and from a dict ([#5]).

### Changed

- `ArgparseDataclass`
    - Positional arguments will be placed *before* subcommands, regardless of the order they occur in the dataclass fields.

### Fixed

- `ArgparseDataclass`
    - Fix bug with resolving PEP 563 stringized type annotations.
    - Forbid name collisions with nested `ArgparseDataclass` fields. Users must now explicitly provide a `dest` variable in the metadata to disambiguate such fields.

## [0.8.2]

2025-03-29

### Fixed

- `ArgparseDataclass`
    - Fix bug with resolving PEP 563 stringized type annotations.

## [0.8.1]

2025-01-20

### Fixed

- `ArgparseDataclass`
    - Support `"count"` action with integer fields.
    - `Literal`-typed fields
        - Support `Optional[Literal[...]]` fields.
        - Validate that parsed values match permitted values.

## [0.8.0]

2025-01-13

### Changed

- Remove `strict` flag from `DictDataclass.from_dict`, instead making it a class-level setting.
- Implicitly convert between `pathlib.Path` and `str` for dict conversion in `JSONDataclass`/`TOMLDataclass` ([#1]).

### Fixed

- Relax type signatures in `TextFileSerializable` private methods to avoid "incompatible definition" `mypy` error ([#3]).

## [0.7.4]

2025-01-07

### Fixed

- Bug with `Optional[List[...]]` dataclass fields in `ArgparseDataclass`.

## [0.7.3]

2024-10-27

### Added

- New flag, `default_help`, for both the class-level `ArgparseDataclassSettings` and `ArgparseDataclassFieldSettings`.
    - If set to `True`, this includes a field's default value in its help string.
    - If set at the class level, applies this behavior to all fields that have a default (unless overridden by field-level setting).

## [0.7.2]

2024-10-20

### Added

- Coverage for Python 3.13 in test configurations.

### Fixed

- Resolving string annotations (or postponed annotations) properly in `ArgparseDataclass.configure_argument`.
- Type annotations for `mypy 1.12.1`.

## [0.7.1]

2024-09-15

### Fixed

- Bug with dict value conversion of union types constructed with `|` operator (Python 3.10 and above).
- Bug with dataclass coercion for nested dicts.
- `TOMLDataclass` formatting of nested dicts.

## [0.7.0]

2024-07-29

### Added

- `TOMLDataclass`
    - Support for top-level and field comments
    - `TOMLDataclassSettings` to configure top-level comments
        - `comment`: set comment explicitly
        - `doc_as_comment`: flag indicating to use class docstring as comment
- `DocFieldSettings` to extract documentation from dataclass fields (supports [PEP 727](https://peps.python.org/pep-0727/))
- New module, `fancy_dataclass.settings`, for mixin and field settings

### Changed

- `DictDataclassSettings`
    - Removed `fully_qualified` flag
    - Instead, `store_type` is now a string, one of `'auto'` (default), `'off'`, `'name'`, `'qualname'`
        - `JSONDataclass` will raise `TypeError` if a subclass does not set it to a value other than `'auto'`
        - `JSONBaseDataclass` sets it to `'qualname'`
- Improved `TOMLDataclass` serialization
- Renamed `DataclassMixinSettings` to `MixinSettings`
- Mixin and field settings now keyword-only if possible
- `DictDataclassSettings`: remove `qualified_type` flag in favor of new field, `store_type` with string designating how to store the type in the dict

### Fixed

- Improved handling of unevaluated type annotations via [`typing.get_type_hints`](https://docs.python.org/3/library/typing.html#typing.get_type_hints), see [PEP 563](https://peps.python.org/pep-0563/)

## [0.6.1]

2024-06-14

### Added

- `ArgparseDataclass`: support for `--version` option (via `version` action)
    - User may set the `version` attribute in `ArgparseDataclassSettings` during inheritance

### Fixed

- `ArgparseDataclass`: Behavior of optional subcommands
    - By default, command-line subcommand optional if the field type is `Optional` (even without a default)
    - `required` flag in field metadata overrides default behavior
    - `required` must be `True` if field is non-`Optional` without a default

## [0.6.0]

2024-06-10

### Added

- New `ArgparseDataclassSettings` fields:
    - `formatter_class`: controls help formatter class for parent parser and subcommands (can be overridden by subcommands)
    - `help_descr_brief`: subcommand help format (brief), used in subcommand help menu
        - By default, this will match the full subcommand help, but lowercased with trailing period removed.

### Changed

- (*Breaking*) `ArgparseDataclass`: `parser_class` and `parser_description` classmethods have become `ArgparseDataclassSettings` fields `parser_class` and `help_descr`.

## [0.5.0]

2024-06-02

### Added

- Explicit `required` metadata flag in `ArgparseDataclass`
- More details in web docs for `JSONDataclass`, `TOMLDataclass`

### Changed

- (*Breaking*) `JSONDataclass` methods `json_encoder` and `json_key_decoder` now public

### Fixed

- Bugs in `ArgparseDataclass`

## [0.4.5]

2024-05-30

### Changed

- `ArgparseDataclass` `subcommand` property to `subcommand_name`

### Fixed

- `ArgparseDataclass`
    - Preserve snake case for positional arguments instead of replacing `_` with `-`

- `DictDataclass`
    - Support `numpy` scalars and arrays
    - Handle string type annotations (see [PEP 563](https://peps.python.org/pep-0563/))

## [0.4.4]

2024-05-06

### Added

- Groups, mutually exclusive groups, and subparsers for `ArgparseDataclass`
    - Nested `ArgparseDataclass` can be used as subparser if `subcommand=True` is set in field metadata
    - `CLIDataclass.run` will invoke subcommand if applicable

### Fixed

- `ArgparseDataclass` boolean flag field properly handles `action="store_false"` with field default `True`
- Field `suppress=False` overrides `suppress_defaults=True`

## [0.4.3]

2024-04-30

### Added

- `fancy_dataclass.func` module with `func_dataclass` wrapper
    - Converts an ordinary function into a parametrized dataclass type
- Documentation and tests for the above

## [0.4.2]

2024-04-29

### Added

- `fancy_dataclass/docs` subfolder containing HTML documentation (accessible without Internet access)

### Changed

- Using [`gadzooks`](https://github.com/jeremander/gadzooks) repo for the following `pre-commit` hooks:
    - `build-docs`: rebuild docs if any source markdown files changed
    - `loc-summarize`: print lines of code summary
    - `check-version`: check version consistency (package, Git tag, built distribution, changelog)

## [0.4.1]

2024-04-22

### Added

- `DictConfig` class for configs stored as untyped dict
- `DataclassAdaptable` mixin to convert one dataclass to another
    - Can be used to handle field name collisions in `DataclassMixin` settings
- `save` and `load` convenience methods for `FileSerializable` (includes `JSONDataclass` and `TOMLDataclass`)

### Changed

- `Config.get_config` returns reference instead of deepcopy
- Class hierarchy of `FileSerializable`
    - Split into `TextSerializable`, `BinarySerializable`
    - `TextFileSerializable` subclasses `BinaryFileSerializable`

## [0.3.1]

2024-04-16

### Added

- Documentation: Badges in README (workflow passing, coverage, docs, etc.)
- CI:
    - More GH Actions code checks
    - Testing Python versions 3.8-3.12 via `hatch` matrix

### Changed

- Top-level `*`-imports mostly limited to mixin classes via `__all__`
- Renamed `Config.configure` context manager to `as_config`
- Renamed `SubprocessDataclass.args` method to `get_args`

### Fixed

- Support for Python 3.8, 3.9 (which lack some newer type annotation features)

## [0.3.0]

2024-04-14

### Added

- `TOMLDataclass` for saving/loading TOML via [`tomlkit`](https://tomlkit.readthedocs.io/en/latest/)
    - Support for loading TOML configurations in `ConfigDataclass`
- `FileSerializable` and `DictFileSerializableDataclass` mixins to factor out shared functionality between JSON/TOML serialization
- Documentation
    - Usage examples for `TOMLDataclass` and `ConfigDataclass`
    - Hosting on Read the Docs [here](https://fancy-dataclass.readthedocs.io/en/latest/)
- CI: Github Actions to automate building/linting/testing

## [0.2.0]

2024-04-13

### Added

- `ConfigDataclass` mixin for global configurations
- Customization of `DataclassMixin`:
    - `DataclassMixinSettings` for mixin class configuration
    - `FieldSettings` for field-specific settings
    - `__post_dataclass_wrap__` hook to customize behavior after `dataclass` decorator is applied (e.g. validating fields at definition time)
- Documentation
    - [Reference pages](README.md) via [`mkdocs-material`](https://squidfunk.github.io/mkdocs-material) and [`mkdocstrings`](https://mkdocstrings.github.io)
    - Basic usage examples for main mixin classes
    - [CHANGELOG](#changelog)
- Linting via [`ruff`](https://docs.astral.sh/ruff/)
- Unit tests
    - Over 90% code coverage, via [`pytest-cov`](https://pytest-cov.readthedocs.io/en/latest/readme.html)

### Changed

- Build via [`hatch`](https://github.com/pypa/hatch)
- Better flattened/nested dataclass conversions

### Fixed

- More robust type handling

## [0.1.0]

2022-06-06

### Added

- `DataclassMixin` class providing extra dataclass features
    - `ArgparseDataclass`: command-line argument parsing
    - `CLIDataclass`: command-line argument parsing and `main` function
    - `DictDataclass`: conversion to/from Python dict
    - `JSONDataclass`: conversion to/from JSON
    - `SQLDataclass`: SQL persistence via `sqlalchemy`
    - `SubprocessDataclass`: call out to another program via `subprocess`

[unreleased]: https://github.com/jeremander/fancy-dataclass/compare/v0.12.0...HEAD
[0.12.0]: https://github.com/jeremander/fancy-dataclass/releases/tag/v0.12.0
[0.11.1]: https://github.com/jeremander/fancy-dataclass/releases/tag/v0.11.1
[0.11.0]: https://github.com/jeremander/fancy-dataclass/releases/tag/v0.11.0
[0.10.2]: https://github.com/jeremander/fancy-dataclass/releases/tag/v0.10.2
[0.10.1]: https://github.com/jeremander/fancy-dataclass/releases/tag/v0.10.1
[0.10.0]: https://github.com/jeremander/fancy-dataclass/releases/tag/v0.10.0
[0.9.0]: https://github.com/jeremander/fancy-dataclass/releases/tag/v0.9.0
[0.8.3]: https://github.com/jeremander/fancy-dataclass/releases/tag/v0.8.3
[0.8.2]: https://github.com/jeremander/fancy-dataclass/releases/tag/v0.8.2
[0.8.1]: https://github.com/jeremander/fancy-dataclass/releases/tag/v0.8.1
[0.8.0]: https://github.com/jeremander/fancy-dataclass/releases/tag/v0.8.0
[0.7.4]: https://github.com/jeremander/fancy-dataclass/releases/tag/v0.7.4
[0.7.3]: https://github.com/jeremander/fancy-dataclass/releases/tag/v0.7.3
[0.7.2]: https://github.com/jeremander/fancy-dataclass/releases/tag/v0.7.2
[0.7.1]: https://github.com/jeremander/fancy-dataclass/releases/tag/v0.7.1
[0.7.0]: https://github.com/jeremander/fancy-dataclass/releases/tag/v0.7.0
[0.6.1]: https://github.com/jeremander/fancy-dataclass/releases/tag/v0.6.1
[0.6.0]: https://github.com/jeremander/fancy-dataclass/releases/tag/v0.6.0
[0.5.0]: https://github.com/jeremander/fancy-dataclass/releases/tag/v0.5.0
[0.4.5]: https://github.com/jeremander/fancy-dataclass/releases/tag/v0.4.5
[0.4.4]: https://github.com/jeremander/fancy-dataclass/releases/tag/v0.4.4
[0.4.3]: https://github.com/jeremander/fancy-dataclass/releases/tag/v0.4.3
[0.4.2]: https://github.com/jeremander/fancy-dataclass/releases/tag/v0.4.2
[0.4.1]: https://github.com/jeremander/fancy-dataclass/releases/tag/v0.4.1
[0.3.1]: https://github.com/jeremander/fancy-dataclass/releases/tag/v0.3.1
[0.3.0]: https://github.com/jeremander/fancy-dataclass/releases/tag/v0.3.0
[0.2.0]: https://github.com/jeremander/fancy-dataclass/releases/tag/v0.2.0
[0.1.0]: https://github.com/jeremander/fancy-dataclass/releases/tag/v0.1.0

[#1]: https://github.com/jeremander/fancy-dataclass/issues/1
[#3]: https://github.com/jeremander/fancy-dataclass/issues/3
[#4]: https://github.com/jeremander/fancy-dataclass/issues/4
[#5]: https://github.com/jeremander/fancy-dataclass/issues/5
[#7]: https://github.com/jeremander/fancy-dataclass/issues/7

<br>

<!-- hide version subsections in nav sidebar -->

<style>
    .md-sidebar--secondary li li {
        display: none;
    }
</style>
