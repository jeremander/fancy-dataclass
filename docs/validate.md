<!-- markdownlint-disable MD052 -->

The [`ValidatedDataclass`][fancy_dataclass.validate.ValidatedDataclass] mixin provides *runtime type validation* of dataclass fields. By default this will check that the type of each field value matches its declared type, raising a [`FieldTypeValidationError`][fancy_dataclass.utils.FieldTypeValidationError] otherwise.

## Usage Example

Define a `ValidatedDataclass`.

```python
from dataclasses import dataclass
from fancy_dataclass import ValidatedDataclass

@dataclass
class A(ValidatedDataclass):
    x: int

# OK
>>> obj = A(1)

# wrong type
>>> obj = A('1')
# FieldTypeValidationError: field 'x' of A: value '1' does not match expected type int
```

## Details

[`ValidatedDataclass`][fancy_dataclass.validate.ValidatedDataclass] enables runtime type-checking of dataclass fields. There are two places where validation can occur:

- Upon *initialization* (construction) of an object.
- Upon *assignment* of a value to a field.

By default, `ValidatedDataclass` will perform validation on both initialization and assignment of every field, but this can be overridden via the settings.

Note that dataclasses configured with `frozen=True` are not mutable, so fields cannot be assigned to new values after initialization at all. See the [Python docs](https://docs.python.org/3/library/dataclasses.html#frozen-instances) for details.

At present, type-checking is done using the [typeguard](https://typeguard.readthedocs.io/en/latest/) library. Be aware that this can entail a performance penalty. For example, validating container types like `list[str]` requires checking the type of all elements of a list, which can be expensive for very long lists.

### Class and Field Settings

You may customize the behavior of a `ValidatedDataclass` subclass by passing keyword arguments upon inheritance (see [mixin class settings](mixin.md#class-settings)). See [`ValidatedDataclassSettings`][fancy_dataclass.validate.ValidatedDataclassSettings] for the full list of settings. For field-specific settings, see [`ValidatedDataclassFieldSettings`][fancy_dataclass.validate.ValidatedDataclassFieldSettings].

To summarize briefly, the `validate_init` flag toggles validation for initialization, and the `validate_assign` flag toggles validation for assignment. The `validate` flag toggles both simultaneously but has lower priority than `validate_init` and `validate_assign`.

### Subclasses

While `ValidatedDataclass` can be used on its own, its functionality is provided automatically in several subclasses in `fancy_dataclass` such as [`DictDataclass`](dict.md), [`JSONDataclass`](json.md), and [`TOMLDataclass`](toml.md). See [Field Validation](dict.md#field-validation) for an example of the validation behavior for `DictDataclass`.

### Custom Validation

🚧 At present, we only support the default type-checking behavior provided by `typeguard`, but we have plans to eventually support custom field validation by interpreting additional per-field metadata. These could be custom callables or potentially static markers such as those in [`annotated_types`](https://github.com/annotated-types/annotated-types).

However, it is fairly simple to add custom validation at the class level. The default validation takes place within the `__post_init__` method of a `ValidatedDataclass`, so you can simply override this method to add custom logic:

```python
def __post_init__(self) -> None:
    # pre-default validation
    # ...
    # default validation
    super().__post_init__()
    # post-default validation
    # ...
```

### Comparison with `pydantic`

The validation capabilities of `fancy_dataclass` are still in their early days. For a more fully-featured validation library, [`pydantic`](https://docs.pydantic.dev/latest) is an excellent choice. Over time, we would like to close the gap so that `fancy_dataclass` can attain similar versatility.

The two libraries take different approaches. `fancy_dataclass` adds validation to ordinary dataclasses via a mixin (`ValidatedDataclass`). `pydantic` has two separate tracks: `pydantic.dataclasses` for dataclasses and the `BaseModel` base class for ordinary classes.

If you prefer `pydantic` for validation but still want `fancy_dataclass` for its other mixins, you can decorate your class with `pydantic.dataclasses.dataclass`:

```python
from fancy_dataclass import CLIDataclass
from pydantic.dataclasses import dataclass


@dataclass
class Example(CLIDataclass):
    """Supports CLI parsing via CLIDataclass and
    field validation via pydantic."""
    val: int
```

The table below summarizes the main differences in validation behavior between `ValidatedDataclass` and `pydantic`:

| | `fancy_dataclass` | `pydantic` |
| --- | --- | --- |
| **Validation on assignment** | Yes by default (opt out with `validate_assign=False`) | No by default (opt in with `validate_assignment=True`) |
| **Type coercion** <br> (e.g. `"1"` → `1`) | No | Yes by default (opt out with `strict=True`) |
| **Custom validation** | 🚧 Not yet supported | Per-field and model-level validators, run before or after default validation |
| **Error reporting** | Only reports the first invalid field | Gathers multiple errors into one |
| **Performance** | Pure Python | Rust core, typically ~10–100x faster |
