from collections.abc import Iterator, Mapping
from dataclasses import Field, fields, is_dataclass
from typing import Any

from typing_extensions import Self, override

from fancy_dataclass.utils import DisjointChainMap, _validate_dataclass_field, check_dataclass


def _check_duplicate_field(mapping1: Mapping[str, Any], mapping2: Mapping[str, Any]) -> None:
    for name in mapping2:
        if name in mapping1:
            raise TypeError(f'duplicate field {name!r}')


class _DataclassFieldValidate:
    """Mixin class for a dataclass which, in __post_init__, performs runtime type-checking on all field values."""

    def __post_init__(self, *args: Any, **kwargs: Any) -> None:
        assert is_dataclass(self)
        for fld in fields(self):
            _validate_dataclass_field(type(self), fld, getattr(self, fld.name))


class _DataclassMapping(Mapping[str, Any]):
    """Mixin class which makes a dataclass type act like a `Mapping` in that its attributes can be looked up with
    index syntax."""

    @override
    def __getitem__(self, key: str) -> Any:
        if hasattr(self, key):
            return getattr(self, key)
        raise KeyError(key)

    @override
    def __iter__(self) -> Iterator[str]:
        return iter(self.__dataclass_fields__)  # type: ignore[attr-defined, no-any-return]

    @override
    def __len__(self) -> int:
        return len(self.__dataclass_fields__)  # type: ignore[attr-defined]

    def __or__(self, other: Mapping[str, Any]) -> DisjointChainMap[str, Any]:
        """Combines this mapping with another, returning an immutable view of their union mapping.
        If any keys overlap, raises a ValueError."""
        _check_duplicate_field(self, other)
        return DisjointChainMap(self) | other

    def __ror__(self, other: Mapping[str, Any]) -> DisjointChainMap[str, Any]:
        _check_duplicate_field(self, other)
        return other | DisjointChainMap(self)

    def override_with(self, **kwargs: Any) -> Self:
        """Returns a new object replacing fields with the given keyword arguments.
        If any keyword argument is not a field name, raises a `TypeError`."""
        kwargs = {**self, **kwargs}
        return type(self)(**kwargs)


class MixinSettings(_DataclassFieldValidate, _DataclassMapping):
    """Base class for settings to be associated with `fancy_dataclass` mixins.

    Each [`DataclassMixin`][fancy_dataclass.mixin.DataclassMixin] class may store a `__settings_type__` attribute
    consisting of a subclass of this class.
    The settings object will be instantiated as a `__settings__` attribute on a mixin subclass when it is defined."""


class FieldSettings(_DataclassFieldValidate, _DataclassMapping):
    """Class storing a bundle of parameters that will be extracted from dataclass field metadata.

    Each [`DataclassMixin`][fancy_dataclass.mixin.DataclassMixin] class may store a `__field_settings_type__` attribute
    which is a `FieldSettings` subclass.
    This specifies which keys in the `field.metadata` dictionary are recognized by the mixin class.
    Other keys will be ignored (unless they are used by other mixin classes)."""

    @classmethod
    def from_field(cls, fld: Field[Any]) -> Self:
        """Constructs a `FieldSettings` object from a
        [`dataclasses.Field`](https://docs.python.org/3/library/dataclasses.html#dataclasses.Field)'s metadata.

        Raises:
            TypeError: If any field has the wrong type"""
        assert check_dataclass(cls)
        kwargs = {key: val for (key, val) in fld.metadata.items() if key in cls.__dataclass_fields__}
        return cls(**kwargs)  # type: ignore[return-value]
