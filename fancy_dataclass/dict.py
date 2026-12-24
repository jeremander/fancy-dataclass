from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from contextlib import suppress
import dataclasses
from dataclasses import Field, InitVar, dataclass
from functools import cache, partial
from types import NoneType
import typing
from typing import (
    Any,
    ClassVar,
    Literal,
    Optional,
    TypeAlias,
    TypeVar,
    cast,
    get_args,
)

from typing_extensions import Self, override

from fancy_dataclass.mixin import DataclassMixin
from fancy_dataclass.settings import FieldSettings, MixinSettings
from fancy_dataclass.utils import (
    MissingRequiredFieldError,
    _dataclass_field_type_cached,
    _get_origin_cached,
    _strip_annotated_type,
    check_dataclass,
    fully_qualified_class_name,
    get_dataclass_fields,
    get_default_field_value,
    issubclass_safe,
    type_is_classvar,
    type_is_union,
    unique_list,
)
from fancy_dataclass.validate import ValidatedDataclass


T = TypeVar('T', bound=DataclassMixin)

AnyDict: TypeAlias = dict[str, Any]
# mode for storing data type in dict
StoreTypeMode: TypeAlias = Literal['off', 'name', 'qualname']
# type of either an alias or list of aliases in descending priority order
FromDictAlias: TypeAlias = str | list[str]
# type of a function which converts a dict value to a dataclass field value in `DictDataclass._from_dict_value`
FromDictValFunc: TypeAlias = Callable[[Any], Any]

# Python 3.12+ wraps types defined as aliases with 'type' keyword in TypeAliasType
_TYPE_ALIAS_TYPE = getattr(typing, 'TypeAliasType', None)


####################
# HELPER FUNCTIONS #
####################

def _from_dict_value_convertible(tp: type['DictDataclass']) -> FromDictValFunc:
    def _from_dict_value(val: Any) -> Any:
        if (
            isinstance(val, tp)  # already converted from a dict
            or (not isinstance(val, dict))
        ):
            return val
        # otherwise, convert from a dict
        return tp.from_dict(val)
    return _from_dict_value

def _list_subclass_from_dict_value(tp: type, convert: FromDictValFunc) -> FromDictValFunc:
    # class may inherit from list[T], so get the parent class
    assert hasattr(tp, '__orig_bases__')
    for base in tp.__orig_bases__:
        origin_type = _get_origin_cached(base)
        if origin_type and issubclass_safe(origin_type, list):
            with suppress(TypeError, ValueError):
                # coerce an arbitrary list to the subclass
                subtype = get_args(base)[0]
                return lambda val: tp(list(map(convert(subtype), val)))
    raise TypeError(f'cannot convert dict value from type {tp.__name__!r}')

def _literal_from_dict_value(val: Any) -> Any:
    for basic_type in [int, str]:
        if isinstance(val, basic_type):
            # subclasses of basic types fail to type-check against Literal values, but we will be more permissive by
            # coercing the value here
            return basic_type(val)
    return val

def _union_from_dict_value(tp: type, convert: FromDictValFunc) -> FromDictValFunc:
    funcs = [convert(subtype) for subtype in get_args(tp)]
    def _from_dict_value(val: Any) -> Any:
        for func in funcs:
            with suppress(Exception):
                # NOTE: will resolve to the first valid type in the Union
                return func(val)
        return val
    return _from_dict_value

def _dict_from_dict_value(
    origin_type: type,
    args: tuple[type, ...],
    convert: Callable[[type], FromDictValFunc],
) -> FromDictValFunc:
    (keytype, valtype) = args
    convert_key = convert(keytype)
    convert_val = convert(valtype)
    return lambda val: origin_type({convert_key(k): convert_val(v) for (k, v) in val.items()})

def _tuple_from_dict_value(
    origin_type: type,
    args: tuple[Any, ...],
    convert: Callable[[type], FromDictValFunc],
) -> FromDictValFunc:
    subtypes = args
    if subtypes and (subtypes[-1] == Ellipsis):
        # homogeneous tuple of arbitrary length
        subtype = subtypes[0]
        return lambda val: origin_type(map(convert(subtype), val))
    # fixed-length tuple
    funcs = [convert(subtype) for subtype in args]
    length = len(args)
    def _from_dict_value(val: Any) -> Any:
        if len(val) != length:
            raise ValueError(f'expected tuple length {length}, got {len(val)}')
        return origin_type(func(elt) for (func, elt) in zip(funcs, val))
    return _from_dict_value

def _iterable_from_dict_value(
    tp: type,
    origin_type: type,
    convert: Callable[[type], FromDictValFunc],
) -> FromDictValFunc:
    args = get_args(tp)
    if issubclass(origin_type, list):
        subtype = args[0]
        return lambda val: origin_type(list(map(convert(subtype), val)))
    if issubclass(origin_type, dict):
        return _dict_from_dict_value(origin_type, args, convert)
    if issubclass(origin_type, tuple):
        return _tuple_from_dict_value(origin_type, args, convert)
    subtype = args[0]
    # NOTE: this will only support types which can be constructed from an Iterable, so things like `range` and non-empty
    # dicts will fail, for instance
    # TODO: should we be more generous and return the identity function in some circumstances?
    return lambda val: type(val)(map(convert(subtype), val))


############
# SETTINGS #
############

@dataclass(frozen=True, kw_only=True)
class DictDataclassSettings(MixinSettings):
    """Class-level settings for the [`DictDataclass`][fancy_dataclass.dict.DictDataclass] mixin.

    Subclasses of `DictDataclass` may set the following options as keyword arguments during inheritance:

    - `suppress_defaults`: suppress default values in the dict, by default
    - `suppress_none`: suppress `None` values in the dict, by default
    - `store_type`: whether and how to store the object's type name in its dict, options are:
        - `off`: do not store the type
        - `name`: store the type name
        - `qualname`: store the fully qualified type name (easiest way to resolve the type from the dict)
    - `flatten`: if `True`, [`DictDataclass`][fancy_dataclass.dict.DictDataclass] subfields will be merged together
    with the main fields (provided there are no name collisions); otherwise, they are nested
    - `allow_extra_fields`: if `False`, raise an error when converting from a dict if unknown fields are present"""

    suppress_defaults: bool = True
    suppress_none: bool = False
    store_type: StoreTypeMode = 'off'
    flatten: bool = False
    allow_extra_fields: bool = True

    def should_store_type(self) -> bool:
        """Returns `True` if the type should be stored (qualified or unqualified) in the output dict."""
        return self.store_type in ['name', 'qualname']

    def _dict_init(self, cls: type) -> AnyDict:
        """Gets the basic skeleton for a dict generated by the given type.
        If `store_type` is `'name'` or `'qualname'`, will include a `type` field to store the type."""
        d = {}
        if self.store_type == 'name':
            d['type'] = cls.__name__
        elif self.store_type == 'qualname':
            d['type'] = fully_qualified_class_name(cls)
        return d


@dataclass(frozen=True, kw_only=True)
class DictDataclassFieldSettings(FieldSettings):
    """Settings for [`DictDataclass`][fancy_dataclass.dict.DictDataclass] fields.

    Each field may define a `metadata` dict containing any of the following entries:

    - `suppress`: flag to suppress this field in the dict representation, unconditionally
        - Note: if the field is a class variable, it is excluded by default; you can set `suppress=False` to force the
        field's inclusion.
        - Note: if set, this will override both `suppress_default` and `suppress_none` (see below)
    - `suppress_default`: flag to suppress this field in the dict if it matches its default value (overrides
    class-level `suppress_defaults`)
    - `suppress_none`: flag to suppress this field in the dict if its value is `None`
    (overrides class-level `suppress_none`)
    - `alias`: alternate name to use for the field, both when converting to and from a dict key
    - `to_dict_alias`: alternate name to use for the field when converting to a dict key (overrides `alias`)
    - `from_dict_alias`: alternate name(s) to use for the field when converting from a dict key (overrides `alias`)
        - If this is a list, [`from_dict`][fancy_dataclass.dict.DictDataclass.from_dict] will search for keys from the
        list in order, using the first key that exists.
    - `flatten`: if set to `True` or `False` and the field is a `DictDataclass`, determines whether to merge subfields
    into the outer dataclass (this overrides the class-level `flatten` setting)"""

    suppress: Optional[bool] = None
    suppress_default: Optional[bool] = None
    suppress_none: Optional[bool] = None
    alias: Optional[str] = None
    to_dict_alias: Optional[str] = None
    from_dict_alias: Optional[FromDictAlias] = None
    flatten: Optional[bool] = None

    def __post_init__(self) -> None:
        self._to_dict_alias: Optional[str]
        self._from_dict_aliases: Optional[list[str]]
        self._all_aliases: list[str]
        super().__post_init__()
        to_dict_alias = self.alias if (self.to_dict_alias is None) else self.to_dict_alias
        object.__setattr__(self, '_to_dict_alias', to_dict_alias)
        match self.from_dict_alias:
            case None:
                from_dict_aliases = None if (self.alias is None) else [self.alias]
            case str():
                from_dict_aliases = [self.from_dict_alias]
            case _:
                from_dict_aliases = self.from_dict_alias
        object.__setattr__(self, '_from_dict_aliases', from_dict_aliases)
        # get all unique aliases associated with the field
        all_aliases = unique_list(
            filter(lambda alias: alias is not None, [to_dict_alias, *(from_dict_aliases or [])])
        )
        object.__setattr__(self, '_all_aliases', all_aliases)

    def _all_aliases_for_name(self, name: str) -> list[str]:
        """Gets all aliases which may be used for the given field name (either `to_dict` or `from_dict`)."""
        if (self._to_dict_alias is not None) and (self._from_dict_aliases is not None):
            # field name itself is not an actual alias that will be used
            return self._all_aliases
        return unique_list([name, *self._all_aliases])


def _should_suppress_dict_value(
    class_settings: DictDataclassSettings,
    fld_settings: DictDataclassFieldSettings,
    fld: Field[Any],
    val: Any,
) -> bool:
    if (suppress_field := fld_settings.suppress) is not None:
        return suppress_field
    # suppress None if field specifies it (falling back on class setting)
    if (
        (val is None) and
        (class_settings.suppress_none if (fld_settings.suppress_none is None) else fld_settings.suppress_none)
    ):
        return True
    # suppress default if field specifies it (falling back on class setting)
    suppress_defaults = (
        class_settings.suppress_defaults
        if (fld_settings.suppress_default is None)
        else fld_settings.suppress_default
    )
    if suppress_defaults and ((default := get_default_field_value(fld)) is not dataclasses.MISSING):
        # suppress values that match the default
        with suppress(ValueError):  # some types may fail to compare
            if val == default:
                return True
    return False


##########
# MIXINS #
##########

class DictDataclass(ValidatedDataclass, validate=True):
    """Mixin class for dataclasses that can be converted to and from a Python dict.

    This inherits from [`ValidatedDataclass`][fancy_dataclass.validate.ValidatedDataclass] with automatic field
    validation active by default.

    A subclass may configure settings by using [`DictDataclassSettings`][fancy_dataclass.dict.DictDataclassSettings]
    or [`ValidatedDataclassSettings`][fancy_dataclass.validate.ValidatedDataclassSettings] fields as keyword arguments
    when inheriting from `DictDataclass`.

    Per-field settings can be passed into the `metadata` argument of each dataclass field.
    See [`DictDataclassFieldSettings`][fancy_dataclass.dict.DictDataclassFieldSettings] and
    [`ValidatedDataclassFieldSettings`][fancy_dataclass.validate.ValidatedDataclassFieldSettings] for the
    full list of settings."""

    __settings_type__: ClassVar[Optional[type[MixinSettings]]] = DictDataclassSettings
    __settings__: ClassVar[Optional[MixinSettings]] = DictDataclassSettings()
    __field_settings_type__: ClassVar[Optional[type[FieldSettings]]] = DictDataclassFieldSettings

    @classmethod
    def _dict_dataclass_settings(cls) -> DictDataclassSettings:
        return cast(DictDataclassSettings, cls._class_settings(base=DictDataclass))

    @classmethod
    def _dict_dataclass_field_settings(cls, name: str) -> DictDataclassFieldSettings:
        return cast(DictDataclassFieldSettings, cls._field_settings(name, base=DictDataclass))

    @classmethod
    @override
    def __post_dataclass_wrap__(cls) -> None:
        # disallow 'type' field when the type needs to be stored in the output dict
        if cls._dict_dataclass_settings().should_store_type():
            for fld in dataclasses.fields(cls):  # type: ignore[arg-type]
                if fld.name == 'type':
                    raise TypeError(
                        f"'type' is a reserved dict field for {cls.__name__}, cannot be used as dataclass field"
                    )
        super().__post_dataclass_wrap__()
        # prevent field name collisions when using 'alias' setting
        alias_set = set()
        settings_map = cast(dict[str, DictDataclassFieldSettings], cls.__field_settings_map__[DictDataclass])
        for (name, settings) in settings_map.items():
            for alias in settings._all_aliases_for_name(name):
                if alias in alias_set:
                    raise TypeError(f'duplicate field name or alias {alias!r}')
                alias_set.add(alias)

    @classmethod
    def _get_flattened_field_names(cls) -> set[str]:
        """Gets the set of flattened field names."""
        class_flatten = cls._dict_dataclass_settings().flatten
        fields = dataclasses.fields(cls)  # type: ignore[arg-type]
        flattened_field_names = set()
        for fld in fields:
            settings = cls._dict_dataclass_field_settings(fld.name)
            tp = _dataclass_field_type_cached(cls, fld.name)  # type: ignore[arg-type]
            if not issubclass_safe(tp, DictDataclass):
                # field cannot be flattened, so ignore any flags
                continue
            if class_flatten:
                flatten_field = settings.flatten is not False
            else:
                flatten_field = bool(settings.flatten)
            if flatten_field:
                flattened_field_names.add(fld.name)
        return flattened_field_names

    @classmethod
    def _to_dict_value_basic(cls, val: Any) -> Any:
        """Converts a value with a basic type to a form appropriate for dict values.

        By default this will return the original value. Subclasses may override the behavior, e.g. to perform
        custom type coercion."""
        return val

    @classmethod
    def _to_dict_value(cls, val: Any, kwarg_dict: AnyDict, *, full: bool = False) -> Any:
        """Converts an arbitrary value to a form appropriate for dict values.

        This will recursively process values within containers (lists, dicts, etc.)."""
        match val:
            case DictDataclass():
                return val._to_dict(kwarg_dict, full=full)
            case list():
                return [cls._to_dict_value(elt, kwarg_dict, full=full) for elt in val]
            case tuple():
                return tuple(cls._to_dict_value(elt, kwarg_dict, full=full) for elt in val)
            case dict():
                return {k: cls._to_dict_value(v, kwarg_dict, full=full) for (k, v) in val.items()}
            case _:
                return cls._to_dict_value_basic(val)

    def _to_dict(self, kwarg_dict: AnyDict, *, full: bool = False) -> AnyDict:
        cls_settings = self._dict_dataclass_settings()
        if kwarg_dict:
            cls_settings = cls_settings.override_with(**kwarg_dict)
        cls = type(self)
        d = cls_settings._dict_init(cls)
        flattened_field_names = self._get_flattened_field_names()
        for fld in get_dataclass_fields(self, include_all=True):
            name = fld.name
            fld_settings = self._dict_dataclass_field_settings(fld.name)
            if (should_suppress := fld_settings.suppress) is None:
                # suppress field by default if it is a ClassVar or InitVar or init=False
                tp = _dataclass_field_type_cached(cls, fld.name)  # type: ignore[arg-type]
                should_suppress = type_is_classvar(tp) or isinstance(tp, InitVar) or (not fld.init)
            if should_suppress:
                continue
            val = getattr(self, name)
            if (not full) and _should_suppress_dict_value(cls_settings, fld_settings, fld, val):
                continue
            if name in flattened_field_names:
                d2 = val._to_dict(kwarg_dict, full=full)
                if 'type' in d2:
                    raise ValueError(f"flattened field {name!r} may not store a 'type' field in dict")
            else:
                key = name if (fld_settings._to_dict_alias is None) else fld_settings._to_dict_alias
                d2 = {key: self._to_dict_value(val, kwarg_dict, full=full)}
            for (inner_key, inner_val) in d2.items():
                if inner_key in d:
                    raise ValueError(f'duplicate field name or alias {inner_key!r}')
                d[inner_key] = inner_val
        return d

    def to_dict(self, **kwargs: Any) -> AnyDict:
        """Converts the object to a Python dict which, by default, suppresses values matching their dataclass defaults.

        Args:
            kwargs: Keyword arguments
            <ul>
                <li>`full`: if `True`, does not suppress `None` or default values</li>
                <li>Additional keyword arguments may correspond to
                [`DictDataclassSettings`][fancy_dataclass.dict.DictDataclassSettings] and will override the class
                settings for this operation</li>
            </ul>
        Returns:
            A dict whose keys match the dataclass's fields"""
        match kwargs:
            case {'full': full, **other_kwargs}:  # type: ignore[used-before-def]
                pass
            case _:
                full = False
                other_kwargs = kwargs
        return self._to_dict(other_kwargs, full=full)

    @classmethod
    def _from_dict_value_basic(cls, tp: type) -> Callable[[Any], Any]:
        """Given a basic type, returns a function which attempts to convert a value to the given type.

        By default this will return the identity function. Subclasses may override the behavior, e.g. to perform custom
        validation or type coercion."""
        return lambda val: val

    @classmethod
    def _from_dict_value(cls, tp: type) -> Callable[[Any], Any]:  # noqa: C901
        """Given a type, returns a function which attempts to convert a value to that type."""
        convert = cls._from_dict_value_cached
        identity = lambda val: val
        tp = cast(type, _strip_annotated_type(tp))
        if tp in [NoneType, Any, 'typing.Any']:  # assume basic data type
            return identity
        if isinstance(tp, InitVar):
            tp = tp.type
        ttp = type(tp)
        if (_TYPE_ALIAS_TYPE is not None) and (ttp is _TYPE_ALIAS_TYPE):
            # Python 3.12 'type' keyword wraps the type in a TypeAliasType
            return convert(tp.__value__)  # type: ignore[attr-defined]
        origin_type = _get_origin_cached(tp)
        if origin_type is None:  # basic class or type
            if ttp is TypeVar:  # type: ignore[comparison-overlap]
                # Can't refer to instantiated type, so we assume a basic data type.
                # This limitation means we can only use TypeVar for basic types.
                return identity
            if issubclass(tp, DictDataclass):  # handle nested DictDataclass fields
                return _from_dict_value_convertible(tp)
            if issubclass(tp, tuple):
                return lambda val: tp(*val)
            if issubclass(tp, dict):
                return tp
            if issubclass(tp, list):
                return _list_subclass_from_dict_value(tp, convert)
            # basic data type
            return cls._from_dict_value_basic(tp)
        if origin_type is Literal:
            return _literal_from_dict_value
        # compound data type
        if type_is_union(tp):
            return _union_from_dict_value(tp, convert)
        if issubclass(origin_type, DictDataclass):
            return _from_dict_value_convertible(origin_type)
        if issubclass(origin_type, Iterable):
            return _iterable_from_dict_value(tp, origin_type, convert)
        return identity

    @classmethod
    @cache
    def _from_dict_value_cached(cls, tp: type) -> Callable[[Any], Any]:
        return cls._from_dict_value(tp)

    @classmethod
    def _get_missing_value(cls, fld: Field[Any]) -> Any:
        """Returns a value associated with the given field if no value is provided."""
        settings = cls._dict_dataclass_field_settings(fld.name)
        alias = settings._from_dict_aliases[0] if settings._from_dict_aliases else None
        raise MissingRequiredFieldError(fld.name, alias=alias)

    @classmethod
    @cache
    def _get_field_key_map_cached(cls) -> dict[str, list[str]]:
        """Gets a dict mapping from field names to the list of corresponding keys to be consumed when converting from
        a dict."""
        flattened_field_names = cls._get_flattened_field_names()
        field_key_map: dict[str, list[str]] = defaultdict(list)
        for fld in get_dataclass_fields(cls, include_all=True):
            settings = cls._dict_dataclass_field_settings(fld.name)
            if fld.name in flattened_field_names:
                tp = _dataclass_field_type_cached(cls, fld.name)  # type: ignore[arg-type]
                assert isinstance(tp, type)
                assert issubclass(tp, DictDataclass)
                inner_map = tp._get_field_key_map_cached()
                inner_names = [name for names in inner_map.values() for name in names]
                field_key_map[fld.name].extend(inner_names)
            else:
                keys = [fld.name] if (settings._from_dict_aliases is None) else settings._from_dict_aliases
                field_key_map[fld.name].extend(keys)
        # error if any from_dict aliases overlap among the fields, flattened or not
        key_set = set()
        for keys in field_key_map.values():
            for key in keys:
                if key in key_set:
                    raise TypeError(f'duplicate field name or alias {key!r}')
                key_set.add(key)
        return field_key_map

    @classmethod
    @cache
    def _dataclass_arg_converter_by_field_cached(cls) -> Mapping[str, Callable[[AnyDict], tuple[Any, set[str]]]]:  # noqa: C901
        check_dataclass(cls)
        fields = get_dataclass_fields(cls, include_all=True)
        flattened_field_names = cls._get_flattened_field_names()
        field_key_map = cls._get_field_key_map_cached()
        def _convert_flattened(
            data: AnyDict,
            keys: list[str],
            tp: type['DictDataclass'],
        ) -> tuple[Any, set[str]]:
            d2 = {key: data[key] for key in keys if (key in data)}
            return (tp.from_dict(d2), set(d2))
        def _convert(
            data: AnyDict,
            keys: list[str],
            from_dict_value: Callable[[Any], Any],
            get_default: Callable[[], Any],
        ) -> tuple[Any, set[str]]:
            for key in keys:
                if key in data:
                    return (from_dict_value(data[key]), {key})
            return (get_default(), set())
        def _get_default(fld: Field[Any]) -> Callable[[], Any]:
            if fld.default == dataclasses.MISSING:
                if fld.default_factory == dataclasses.MISSING:
                    return lambda: cls._get_missing_value(fld)
                return fld.default_factory
            return lambda: dataclasses.MISSING  # sentinel
        converters = {}
        for fld in fields:
            if not fld.init:  # ignore fields where init=False
                continue
            tp = _dataclass_field_type_cached(cls, fld.name)  # type: ignore[arg-type]
            # ignore ClassVars
            if _get_origin_cached(tp) is ClassVar:
                continue
            if fld.name in flattened_field_names:
                assert isinstance(tp, type)
                assert issubclass(tp, DictDataclass)
                keys = field_key_map.get(fld.name, [])
                converters[fld.name] = partial(_convert_flattened, keys=keys, tp=tp)
            else:
                keys = field_key_map[fld.name]
                field_type = _dataclass_field_type_cached(cls, fld.name)  # type: ignore[arg-type]
                from_dict_value = cls._from_dict_value_cached(field_type)
                get_default = cache(_get_default(fld))
                converters[fld.name] = partial(
                    _convert,
                    keys=keys,
                    from_dict_value=from_dict_value,
                    get_default=get_default,
                )
        return converters

    @classmethod
    def _dataclass_args_from_dict(cls, data: AnyDict) -> AnyDict:
        """Given a dict of arguments, performs type conversion and/or validity checking, then returns a new dict that
        can be passed to the class's constructor.

        Args:
            data: Dict to convert into keyword args

        Returns:
            Keyword args for the class constructor"""
        converter_by_field = cls._dataclass_arg_converter_by_field_cached()
        kwargs = {}
        consumed_keys: set[str] = set()
        for (name, converter) in converter_by_field.items():
            (val, keys) = converter(data)
            if val is not dataclasses.MISSING:
                kwargs[name] = val
            consumed_keys.update(keys)
        if (not cls._dict_dataclass_settings().allow_extra_fields) and (len(consumed_keys) < len(data)):
            # error if there are unknown fields when they are not allowed
            unknown_fields = [key for key in data if (key not in consumed_keys)]
            raise ValueError(f'unknown dict fields for {cls.__name__}: {unknown_fields!r}')
        return kwargs

    @classmethod
    def _get_type_from_dict(cls, data: AnyDict) -> type[Self]:
        typename = data.get('type')
        if (typename is None) or ('type' in cls.__dataclass_fields__):  # type: ignore[attr-defined]
            # type field is unspecified *or* 'type' is an expected dataclass field: use the calling class
            return cls
        cls_name = fully_qualified_class_name(cls) if ('.' in typename) else cls.__name__
        if cls_name == typename:  # type name already matches this class
            return cls
        # tp must be a subclass of cls
        # the name must be in scope to be found, allowing two alternatives for retrieval:
        # option 1: all subclasses of this DictDataclass are defined in the same module as the base class
        # option 2: the name is fully qualified, so the name can be loaded into scope
        return cls.get_subclass_with_name(typename)

    @classmethod
    def from_dict(cls, data: AnyDict, **kwargs: Any) -> Self:
        """Constructs an object from a dictionary of fields.

        This may also perform some basic type/validity checking.

        Args:
            data: Dict to convert into an object
            kwargs: Keyword arguments

        Returns:
            Converted object of this class"""
        # first establish the type, which may be present in the 'type' field of the dict
        tp = cls._get_type_from_dict(data)
        if tp is not cls:
            # call from_dict on the subclass in case it has its own custom implementation
            # (remove the type name before passing to the constructor)
            d2 = {key: val for (key, val) in data.items() if (key != 'type')}
            return tp.from_dict(d2, **kwargs)
        return tp(**tp._dataclass_args_from_dict(data))
