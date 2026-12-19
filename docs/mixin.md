<!-- markdownlint-disable MD046 MD052 -->

`fancy_dataclass` makes use of *mixin* classes to extend ordinary dataclasses with custom features.

Mixin classes inherit from a base class called [`DataclassMixin`][fancy_dataclass.mixin.DataclassMixin]. A class may inherit from multiple mixin classes. Below is a list of pre-defined mixin classes which can be imported.

- [CLI Parsing](cli.md)
    - [`CLIDataclass`][fancy_dataclass.cli.CLIDataclass]
- [Configurations](config.md)
    - [`ConfigDataclass`][fancy_dataclass.config.ConfigDataclass]
- Documentation Strings
    - [`DocDataclass`][fancy_dataclass.doc.DocDataclass]
- Serialization
    - [Python dicts](dict.md)
        - [`DictDataclass`][fancy_dataclass.dict.DictDataclass]
    - [JSON](json.md)
        - [`JSONDataclass`][fancy_dataclass.json.JSONDataclass]
    - [TOML](toml.md)
        - [`TOMLDataclass`][fancy_dataclass.toml.TOMLDataclass]
- [SQL Persistence](sql.md)
    - [`SQLDataclass`][fancy_dataclass.sql.SQLDataclass]
- [Subprocess Calls](subprocess.md)
    - [`SubprocessDataclass`][fancy_dataclass.subprocess.SubprocessDataclass]
- [Version Management](versioned.md)
    - [`VersionedDataclass`][fancy_dataclass.versioned.VersionedDataclass]

!!! note

    When inheriting from dataclass mixins, it is required to use the `@dataclass` [decorator](https://docs.python.org/3/library/dataclasses.html#dataclasses.dataclass) on the class itself:

    ```python
    from dataclasses import dataclass
    from fancy_dataclass import JSONDataclass

    class Foo(JSONDataclass):  # BAD
        ...

    @dataclass
    class Bar(JSONDataclass):  # GOOD
        ...
    ```

Mixin classes have two kinds of settings: *class settings* and *field settings*. Class settings govern the behavior of the class itself, while field settings control individual dataclass fields.

Note that both of these types of settings are associated with the classes themselves, not *instances*.

## Class Settings

Each mixin class has an associated class settings type, which can be accessed via the `__settings_type__` attribute on any base mixin class which defines its own settings. `DictDataclass` is one such base class. It also has a default setting, accessed via the `__settings__` attribute.

For example:

```python
from fancy_dataclass import DictDataclass

DictDataclass.__settings_type__
# fancy_dataclass.dict.DictDataclassSettings

DictDataclass.__settings__
# DictDataclassSettings(suppress_defaults=True, suppress_none=False, store_type='off', flatten=False, allow_extra_fields=True)
```

To override the default settings on a custom subclass, pass extra keyword arguments when inheriting from the mixin, e.g.

```python
from dataclasses import dataclass

from fancy_dataclass import DictDataclass

@dataclass
class MyDataclass(DictDataclass, suppress_defaults=False):
    ...

MyDataclass._dict_dataclass_settings()
# DictDataclassSettings(suppress_defaults=False, suppress_none=False, store_type='off', flatten=False, allow_extra_fields=True)
```

You can pass such keyword arguments even when inheriting from *multiple* mixin classes. See [Multiple Inheritance](#multiple-inheritance).

## Field Settings

Whereas class settings affect the behavior of the whole class, field settings are attached to each individual dataclass *field*. The field settings type associated with a base mixin class can be found in its `__field_settings__` attribute. To override the default settings for a field, simply specify them as part of the `metadata` of the `field` constructor for that field. For example:

```python
from dataclasses import dataclass, field

from fancy_dataclass import JSONDataclass

@dataclass
class Circle(JSONDataclass):
    radius: float = field(
        default=1.0,
        metadata={'suppress_default': True},
    )
```

This will cause the `radius` field to be suppressed when serializing a `Circle` to JSON when its value equals the default.

## Multiple Inheritance

It is often useful to inherit from multiple mixin classes to enhance a dataclass with multiple behaviors. Here is an example of using both [`DictDataclass`](dict.md) for dict conversion and [`CLIDataclass`](cli.md) for CLI argument parsing.

```python
from dataclasses import dataclass, field
from typing import Optional

from fancy_dataclass import CLIDataclass, DictDataclass

@dataclass
class User(
    # inherit from multiple mixin classes
    DictDataclass,
    CLIDataclass,
    # setting for DictDataclass
    suppress_defaults=False,
    # settings for CLIDataclass
    help_descr='User info.',
    show_default=True,
):
    # field definitions
    name: str = 'Jane Doe'
    age: Optional[int] = field(
        default=35,
        metadata={
            'suppress_none': True,  # setting for DictDataclass
            'show_default': False,  # setting for CLIDataclass
        }
    )
```

In this example, we customize class settings and field settings for both mixin classes. This works as long as there are no name collisions between the settings type fields (in this case, there aren't).

If you want to do the same thing in a more type-safe way, you can use explicit settings types instead. This library follows the naming convention that for every mixin class, say, `MixinDataclass`, the associated class settings type (if it exists) will be `MixinDataclassSettings`, and the field settings type will be `MixinDataclassFieldSettings`. The settings types also behave similarly to Python `dict`s, so they can be unpacked with `**` and combined with `|`. The settings types defined in `fancy_dataclass`, like the mixin types, are importable from the top-level `fancy_dataclass` package.

Here is a revised version of the `User` example above using explicit settings types:

```python
from dataclasses import dataclass, field
from typing import Optional

from fancy_dataclass import (
    CLIDataclass,
    CLIDataclassFieldSettings,
    CLIDataclassSettings,
    DictDataclass,
    DictDataclassFieldSettings,
    DictDataclassSettings,
)

dict_class_settings = DictDataclassSettings(suppress_defaults=False)
cli_class_settings = CLIDataclassSettings(help_descr='User info', show_default=True)
dict_age_settings = DictDataclassFieldSettings(suppress_none=True)
cli_age_settings = CLIDataclassFieldSettings(show_default=False)

@dataclass
class User(
    # inherit from multiple mixin classes
    DictDataclass,
    CLIDataclass,
    # combine class settings together
    **(dict_class_settings | cli_class_settings),
):
    # field definitions
    name: str = 'Jane Doe'
    age: Optional[int] = field(
        default=35,
        # combine field settings together
        metadata=dict_age_settings | cli_age_settings,
    )
```

While this style is much more verbose, it significantly improves the ability for static type-checkers like [`mypy`](https://mypy.readthedocs.io/en/stable/) to warn about incorrect settings types, typos in the field names, and the like.
