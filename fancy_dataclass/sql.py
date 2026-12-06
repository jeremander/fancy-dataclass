from collections.abc import Callable
from dataclasses import MISSING, Field, dataclass, fields, is_dataclass
from datetime import datetime
from typing import (
    Any,
    ClassVar,
    Optional,
    TypeAlias,
    TypeVar,
    cast,
    get_args,
)

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, LargeBinary, Numeric, PickleType, String, Table
import sqlalchemy.orm
from typing_extensions import dataclass_transform

from fancy_dataclass.mixin import DataclassMixin
from fancy_dataclass.settings import FieldSettings
from fancy_dataclass.utils import (
    _UNION_TYPES,
    _dataclass_field_type_cached,
    _get_origin_cached,
    get_default_field_value,
    issubclass_safe,
    safe_dict_update,
)


T = TypeVar('T')
Registry: TypeAlias = sqlalchemy.orm.decl_api.registry

# default sqlalchemy registry
DEFAULT_REGISTRY = sqlalchemy.orm.registry()


def get_column_type(tp: type) -> type:
    """Converts from a Python type to a corresponding sqlalchemy column type.

    Args:
        tp: A Python type

    Returns:
        Corresponding sqlalchemy column type"""
    if issubclass(tp, str):
        return String
    if issubclass(tp, bool):
        return Boolean
    if issubclass(tp, int):
        return Integer
    if issubclass(tp, float):
        return Numeric
    if issubclass(tp, bytes):
        return LargeBinary
    if issubclass(tp, datetime):
        return DateTime
    return PickleType

def _get_base_type_for_field_type(field_type: Any) -> type:
    """Unwraps a compound type wrapping a base type."""
    origin = _get_origin_cached(field_type)
    if not origin:
        return cast(type, field_type)
    if origin in _UNION_TYPES:
        # use the type of the first argument
        # (column should be nullable by default if the type is optional)
        tp_args = get_args(field_type)
        return _get_base_type_for_field_type(tp_args[0])
    # some other compound type
    return cast(type, origin)


############
# SETTINGS #
############

@dataclass(frozen=True, kw_only=True)
class SQLDataclassFieldSettings(FieldSettings):
    """Settings for [`SQLDataclass`][fancy_dataclass.sql.SQLDataclass] fields.

    Each field may define a `metadata` dict containing any of the following entries:

    - `sql_column_type`: a
    [`sqlalchemy.Column`]((https://docs.sqlalchemy.org/en/20/core/metadata.html#sqlalchemy.schema.Column) type to use
    for this field
    - `sql_column_kwargs`: dict of keyword arguments passed to the `sqlalchemy.Column` constructor
    - `sql_exclude`: if `True`, exclude this field as a table column (default `False`)
    - `sql_primary_key`: if `True`, make this column a primary key
    - `sql_foreign_keys`: list of foreign keys associated with this field, each a string of the form
    `[TABLE_NAME].[COLUMN_NAME]`.
    """

    sql_column_type: Optional[type] = None
    sql_column_kwargs: Optional[dict[str, Any]] = None
    sql_exclude: bool = False
    sql_primary_key: bool = False
    sql_foreign_keys: Optional[tuple[str, ...] | list[str]] = None

    def __post_init__(self) -> None:
        if isinstance(self.sql_foreign_keys, str):
            # generously convert string to singleton list
            object.__setattr__(self, 'sql_foreign_keys', (self.sql_foreign_keys,))
        super().__post_init__()


##########
# MIXINS #
##########

class SQLDataclass(DataclassMixin):
    """A dataclass backed by a SQL table using the [sqlalchemy](https://www.sqlalchemy.org) ORM.

    Per-field settings can be passed into the `metadata` argument of each dataclass field.
    See [`SQLDataclassFieldSettings`][fancy_dataclass.sql.SQLDataclassFieldSettings] for the full list of settings.

    All dataclass fields will be mapped to SQL columns unless their metadata is marked with `sql_exclude=True`.

    Each field may also contain a `"sql_column_kwargs"` entry in its `metadata` dict. This will provide optional
    keyword arguments to be passed to sqlalchemy's
    [`Column`](https://docs.sqlalchemy.org/en/20/core/metadata.html#sqlalchemy.schema.Column) constructor.

    Some types are invalid for SQL columns; if such a type occurs, a `TypeError` will be raised."""

    __field_settings_type__ = SQLDataclassFieldSettings
    __table__: ClassVar[Table]

    @classmethod
    def _get_columns_for_field(cls, fld: Field[Any]) -> dict[str, Column[Any]]:
        """Given a dataclass field for the class, returns a dict from column names to `sqlalchemy.Column` objects."""
        settings = cast(SQLDataclassFieldSettings, cls._field_settings(fld.name, base=SQLDataclass))
        if settings.sql_exclude:  # skip fields whose 'sql_exclude' setting is True
            return {}
        column_type = settings.sql_column_type
        tp = _dataclass_field_type_cached(cls, fld.name)  # type: ignore[arg-type]
        tp = _get_base_type_for_field_type(tp)
        if column_type is None:
            if issubclass_safe(tp, SQLDataclass):  # nested SQLDataclass
                return cast(type[SQLDataclass], tp).get_columns()
            column_type = get_column_type(tp)
        # TODO: setting columns with nullable=False seems to break things for nested SQLDataclasses
        column_kwargs = {}
        if (default := get_default_field_value(fld)) is not MISSING:
            column_kwargs['default'] = default
        if settings.sql_primary_key:
            column_kwargs['primary_key'] = True
        # get additional keyword arguments from 'column' section of metadata, if present
        column_kwargs.update(settings.sql_column_kwargs or {})
        foreign_keys = [ForeignKey(key) for key in (settings.sql_foreign_keys or [])]
        column: Column[Any] = Column(fld.name, column_type, *foreign_keys, **column_kwargs)
        return {fld.name: column}

    @classmethod
    def get_columns(cls) -> dict[str, Column[Any]]:
        """Gets a mapping from the class's field names to `sqlalchemy.Column` objects.

        Returns:
            Dict from column names to `Column` objects"""
        cols = {}
        for fld in fields(cls):  # type: ignore[arg-type]
            cols.update(cls._get_columns_for_field(fld))
        return cols


@dataclass_transform()
def register(
    registry: Registry = DEFAULT_REGISTRY,
    *,
    table_name: Optional[str] = None,
    extra_columns: Optional[dict[str, Column[Any]]] = None,
) -> Callable[[type[SQLDataclass]], type[SQLDataclass]]:
    """Decorator that registers a sqlalchemy table for a [`SQLDataclass`][fancy_dataclass.sql.SQLDataclass].

    NOTE: this can be used without first wrapping the class in a `dataclass` decorator. If so, the default parameters
    to `dataclass` will be used.

    Args:
        registry: `sqlalchemy` registry for mapping the class to a SQL table
        table_name: name of the `sqlalchemy` table (defaults to the class name)
        extra_columns: Additional columns (beyond the dataclass fields) to be stored in the table

    Returns:
        A decorator mapping a `SQLDataclass` type to a registered sqlalchemy table"""
    def _orm_table(cls: type[SQLDataclass]) -> type[SQLDataclass]:
        nonlocal table_name
        if not issubclass(cls, SQLDataclass):
            raise TypeError(f'{cls.__name__} is not a SQLDataclass')
        if not is_dataclass(cls):
            cls = dataclass(cls)
        cols: dict[str, Column[Any]] = {}
        safe_dict_update(cols, cls.get_columns())  # pyrefly: ignore[missing-attribute]
        if extra_columns:
            safe_dict_update(cols, extra_columns)
        primary_keys = [name for (name, col) in cols.items() if col.primary_key]
        if primary_keys:  # ensure primary keys come first
            new_cols = {}
            for key in primary_keys:
                new_cols[key] = cols.pop(key)
            new_cols.update(cols)
            cols = new_cols
        else:
            if '_id' in cols:
                raise ValueError(f'no primary key found for {cls.__name__!r}')
            # add an auto-incrementing primary key with '_id' column
            cols = {'_id': Column('_id', Integer, primary_key=True, autoincrement=True), **cols}
        table_name = cls.__name__ if (table_name is None) else table_name
        cls.__table__ = Table(table_name, registry.metadata, *cols.values())
        return registry.mapped(cls)
    return _orm_table
