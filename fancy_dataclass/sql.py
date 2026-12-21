from collections.abc import Collection, Iterable, Mapping, Sequence
from copy import copy
from dataclasses import MISSING, Field, dataclass, fields, is_dataclass
from functools import wraps
import inspect
from typing import (
    Any,
    ClassVar,
    ForwardRef,
    Optional,
    TypeAlias,
    TypeVar,
    cast,
    get_args,
    get_origin,
)

from sqlalchemy import (
    Column,
    Connection,
    Engine,
    ForeignKey,
    Integer,
    PickleType,
    Table,
)
import sqlalchemy.orm
from sqlalchemy.orm import Relationship, relationship
from sqlalchemy.sql.sqltypes import TypeEngine
from typing_extensions import override

from fancy_dataclass.mixin import DataclassMixin
from fancy_dataclass.settings import FieldSettings, MixinSettings
from fancy_dataclass.utils import (
    _UNION_TYPES,
    DataclassType,
    TypeLike,
    _dataclass_field_type_cached,
    _get_origin_cached,
    get_default_field_value,
    issubclass_safe,
    safe_dict_update,
)


T = TypeVar('T')

Registry: TypeAlias = sqlalchemy.orm.decl_api.registry
Bind: TypeAlias = Engine | Connection
TableArgs: TypeAlias = dict[str, Any] | tuple[Any, ...]

# default sqlalchemy registry
DEFAULT_REGISTRY = sqlalchemy.orm.registry()


####################
# HELPER FUNCTIONS #
####################

def _get_column_type(tp: type, *, registry: Registry = DEFAULT_REGISTRY) -> TypeEngine[Any]:
    """Converts from a Python type to a corresponding sqlalchemy column type.

    Args:
        tp: A Python type
        registry: A sqlalchemy registry which implements the type map via its `_resolve_type` method

    Returns:
        Corresponding sqlalchemy column type"""
    if (col_type := registry._resolve_type(tp)) is None:
        return PickleType()
    return col_type

def _get_base_type_for_field_type(field_type: Any, *, unwrap_collections: bool) -> type:
    """Unwraps a compound type wrapping a base type.
    If unwrap_collections=False, only extracts the first non-null type from a union.
    Otherwise, also unwraps collection types."""
    origin = _get_origin_cached(field_type)
    if origin in _UNION_TYPES:
        args = tuple(arg for arg in get_args(field_type) if arg is not None)
        # use the type of the first argument
        return _get_base_type_for_field_type(args[0], unwrap_collections=unwrap_collections)
    if unwrap_collections and issubclass_safe(origin, Collection):
        args = get_args(field_type)
        return _get_base_type_for_field_type(args[0], unwrap_collections=unwrap_collections)
    return cast(type, field_type)

def _get_table_args_and_kwargs(table_args: Optional[TableArgs]) -> tuple[tuple[Any, ...], dict[str, Any]]:
    """Given TableArgs of a flexible type, returns a pair (positional args, keyword args)."""
    if not table_args:
        return ((), {})
    if isinstance(table_args, Mapping):
        return ((), dict(table_args))
    # otherwise, a tuple
    if isinstance(table_args[-1], Mapping):
        return (tuple(table_args[:-1]), dict(table_args[-1]))
    return (tuple(table_args), {})

def _ensure_primary_key_cols_are_first(
    cols: dict[str, Column[Any]],
    cls_name: str,
    auto_key: Optional[str],
) -> dict[str, Column[Any]]:
    """Given a mapping from names to columns, returns a new one where the primary keys come first.
    If no primary key is present and auto_key is not `None`, puts a new primary key column with that name as the first
    column."""
    primary_keys = {name for (name, col) in cols.items() if col.primary_key}
    if primary_keys:
        # re-sort columns to ensure primary keys come first
        return dict(sorted(cols.items(), key=lambda pair: pair[0] not in primary_keys))
    err = f'no primary key found for {cls_name!r}'
    if auto_key is None:
        raise ValueError(err)
    if auto_key in cols:
        raise ValueError(
            f'{err}, and could not generate automatic primary key column with name {auto_key!r} since this '
            'column already exists'
        )
    # add an auto-incrementing primary key
    return {auto_key: Column(auto_key, Integer, primary_key=True), **cols}

def _omit_from_init(cls: DataclassType, names: Iterable[str]) -> None:
    """Given a class and a list of field names, overwrites the class's __init__ method so as to remove arguments for
    those field names.
    This has a similar effect as if init=False were set for these fields."""
    name_set = set(names)
    orig_init = cls.__init__
    orig_sig = inspect.signature(orig_init)
    params = [param for param in orig_sig.parameters.values() if (param.name not in name_set)]
    new_sig = inspect.Signature(params)
    omit_params = [name for name in orig_sig.parameters if (name in name_set)]
    @wraps(orig_init)
    def __init__(self: Any, *args: Any, **kwargs: Any) -> None:
        bound = new_sig.bind(self, *args, **kwargs)
        kwargs = {key: val for (key, val) in bound.arguments.items() if (key != 'self')}
        kwargs.update(dict.fromkeys(omit_params, None))
        orig_init(self, **kwargs)
    __init__.__signature__ = new_sig  # type: ignore[attr-defined]
    cls.__init__ = __init__  # type: ignore[method-assign]

def _collection_class_for_field_type(field_type: TypeLike) -> Optional[type]:
    """Given a field type, returns an associated collection class which will be passed as the collection_class argument
    to a `sqlalchemy.orm.relationship`, if applicable."""
    if (origin := get_origin(field_type)) is None:
        return None
    for coll_type in [list, set, tuple]:
        if issubclass_safe(origin, coll_type):
            return coll_type
    return None


############
# SETTINGS #
############

@dataclass(frozen=True, kw_only=True)
class SQLDataclassSettings(MixinSettings):
    """Class-level settings for [`SQLDataclass`][fancy_dataclass.sql.SQLDataclass].

    Subclasses of `SQLDataclass` may set the following options as keyword arguments during inheritance:

    - `sql_table_name`: name of the `sqlalchemy` table (defaults to the class name)
    - `sql_extra_columns`: additional columns (beyond the dataclass fields) to be stored in the table
    - `sql_table_args`: keyword arguments to be passed to the `sqlalchemy.Table` constructor for the class's table,
    can be: 1) dict of keyword args, or 2) tuple of positional args whose last entry can be a dict of keyword args,
    see [Declarative Table Configuration](https://docs.sqlalchemy.org/en/21/orm/declarative_tables.html#declarative-table-configuration)
    - `sql_auto_primary_key`: if no primary key field is specified, automatically creates an implicit one if this is set
    to a string
    - `sql_registry`: a
    [`sqlalchemy.orm.registry`](https://docs.sqlalchemy.org/en/21/orm/mapping_api.html#sqlalchemy.orm.registry) instance
    for mapping the class to a SQL table
        - If `None`, does not set up a mapping (useful for base classes)
    """

    sql_table_name: Optional[str] = None
    sql_extra_columns: Optional[dict[str, Column[Any]]] = None
    sql_table_args: Optional[dict[str, Any] | tuple[Any, ...]] = None
    sql_auto_primary_key: Optional[str] = '_id'
    sql_registry: Optional[Registry] = DEFAULT_REGISTRY


@dataclass(frozen=True, kw_only=True)
class SQLDataclassFieldSettings(FieldSettings):
    """Settings for [`SQLDataclass`][fancy_dataclass.sql.SQLDataclass] fields.

    Each field may define a `metadata` dict containing any of the following entries:

    - `sql_column_name`: name of the database column (default is the field name, must be unique from all other columns)
    - `sql_column_type`: a
    [`sqlalchemy.Column`]((https://docs.sqlalchemy.org/en/20/core/metadata.html#sqlalchemy.schema.Column) type to use
    for this field
    - `sql_column_kwargs`: dict of keyword arguments passed to the `sqlalchemy.Column` constructor
    - `sql_primary_key`: if `True`, make this column a primary key
    - `sql_exclude`: if `True`, exclude this field as a table column (default `False`)
    - `sql_foreign_keys`: list of foreign keys associated with this field, each a string of the form
    `[TABLE_NAME].[COLUMN_NAME]`
    - `sql_relationship`:
        - If a `sqlalchemy.orm.Relationship` instance, use it to configure the field as a relationship-derived property.
        - If `True`, designate the field as a relationship-derived property with the default settings.
        - If `False`, designate the field as an ordinary column, not a relationship.
    """

    sql_column_name: Optional[str] = None
    sql_column_type: Optional[type[TypeEngine[Any]] | TypeEngine[Any]] = None
    sql_column_kwargs: Optional[dict[str, Any]] = None
    sql_primary_key: bool = False
    sql_exclude: bool = False
    sql_foreign_keys: Optional[tuple[str, ...] | list[str]] = None
    sql_relationship: bool | Relationship[Any] = False

    def __post_init__(self) -> None:
        if isinstance(self.sql_foreign_keys, str):
            # generously convert string to singleton tuple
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

    __settings_type__: ClassVar[Optional[type[MixinSettings]]] = SQLDataclassSettings
    __settings__: ClassVar[Optional[MixinSettings]] = SQLDataclassSettings()
    __field_settings_type__ = SQLDataclassFieldSettings

    # sqlalchemy.Table object backing this class
    __table__: ClassVar[Optional[Table]]
    # sqlalchemy.orm.registry object used to map the class to a SQL table
    sql_registry: ClassVar[Optional[Registry]]

    @classmethod
    def _sql_dataclass_settings(cls) -> SQLDataclassSettings:
        return cast(SQLDataclassSettings, cls._class_settings(base=SQLDataclass))

    @classmethod
    def _sql_dataclass_field_settings(cls, name: str) -> SQLDataclassFieldSettings:
        return cast(SQLDataclassFieldSettings, cls._field_settings(name, base=SQLDataclass))

    @classmethod
    @override
    def __post_dataclass_wrap__(cls) -> None:
        super().__post_dataclass_wrap__()
        if cls.__dataclass_params__.frozen:  # type: ignore[attr-defined]
            raise TypeError('cannot make dataclass with frozen=True when inheriting from SQLDataclass')
        settings = cls._sql_dataclass_settings()
        # store the registry object as a class attribute
        cls.sql_registry = settings.sql_registry
        if settings.sql_registry is None:
            # do not set up a table mapping
            cls.__table__ = None
            return
        cols: dict[str, Column[Any]] = {}
        safe_dict_update(cols, cls.get_columns())  # pyrefly: ignore[missing-attribute]
        if settings.sql_extra_columns:
            safe_dict_update(cols, settings.sql_extra_columns)
        cols = _ensure_primary_key_cols_are_first(cols, cls.__name__, settings.sql_auto_primary_key)
        table_name = cls.__name__ if (settings.sql_table_name is None) else settings.sql_table_name
        (table_args, table_kwargs) = _get_table_args_and_kwargs(settings.sql_table_args)
        cls.__table__ = Table(
            table_name,
            settings.sql_registry.metadata,
            *cols.values(),
            *table_args,
            **table_kwargs,
        )
        relationships = cls.get_relationships()
        properties = relationships
        settings.sql_registry.map_imperatively(cls, cls.__table__, properties=properties)
        # force any relationship fields to set init=False
        assert is_dataclass(cls)
        for fld in fields(cls):
            if fld.name in relationships:
                fld.init = False
        _omit_from_init(cls, list(relationships))

    @classmethod
    def _get_columns_for_field(cls, fld: Field[Any]) -> dict[str, Column[Any]]:
        """Given a dataclass field for the class, returns a dict from column names to `sqlalchemy.Column` objects."""
        settings = cls._sql_dataclass_field_settings(fld.name)
        if (settings.sql_relationship is not False) or settings.sql_exclude:
            # skip fields which are relationships or whose 'sql_exclude' setting is True
            return {}
        column_name = fld.name if (settings.sql_column_name is None) else settings.sql_column_name
        column_type = settings.sql_column_type
        field_type = _dataclass_field_type_cached(cls, fld.name)  # type: ignore[arg-type]
        base_type = _get_base_type_for_field_type(field_type, unwrap_collections=False)
        if column_type is None:
            if issubclass_safe(field_type, SQLDataclass):  # nested SQLDataclass
                return cast(type[SQLDataclass], base_type).get_columns()
            column_type = _get_column_type(base_type)
        # TODO: non-optional fields should set nullable=False, but this seems to break things for nested SQLDataclasses?
        column_kwargs = {}
        if (default := get_default_field_value(fld)) is not MISSING:
            column_kwargs['default'] = default
        if settings.sql_primary_key:
            column_kwargs['primary_key'] = True
        # get additional keyword arguments from 'column' section of metadata, if present
        column_kwargs.update(settings.sql_column_kwargs or {})
        foreign_keys = [ForeignKey(key) for key in (settings.sql_foreign_keys or [])]
        column: Column[Any] = Column(column_name, column_type, *foreign_keys, **column_kwargs)
        return {column_name: column}

    @classmethod
    def get_columns(cls) -> dict[str, Column[Any]]:
        """Gets a mapping from column names to `sqlalchemy.Column` objects.

        Returns:
            Dict from column names to `Column` objects"""
        cols: dict[str, Column[Any]] = {}
        for fld in fields(cls):  # type: ignore[arg-type]
            for (key, val) in cls._get_columns_for_field(fld).items():
                # prevent duplicate column names
                if key in cols:
                    raise ValueError(f'duplicate column name {key!r}')
                cols[key] = val
        return cols

    @classmethod
    def _get_relationship_for_field(cls, fld: Field[Any]) -> Optional[Relationship[Any]]:
        """Given a dataclass field for the class, returns a `sqlalchemy.orm.Relationship` object corresponding to the
        field if it is configured as such, and `None` otherwise."""
        settings = cls._sql_dataclass_field_settings(fld.name)
        if (settings.sql_relationship is False) or settings.sql_exclude:
            # skip fields which are not relationships or whose 'sql_exclude' setting is True
            return None
        # TODO: this evaluates eagerly, causing problems for cyclic references which are not stringized,
        # but perhaps we can defer evaluation further?
        field_type = _dataclass_field_type_cached(cls, fld.name)  # type: ignore[arg-type]
        base_type = _get_base_type_for_field_type(field_type, unwrap_collections=True)
        if isinstance(base_type, ForwardRef):
            # extract referenced type from a ForwardRef
            base_type = base_type.__forward_arg__
        if isinstance(settings.sql_relationship, Relationship):
            rel = settings.sql_relationship
            if rel.argument is None:
                # fill in the table argument based on the field type
                rel = copy(rel)
                rel.argument = base_type
            return rel
        collection_class = _collection_class_for_field_type(field_type)
        return relationship(base_type, collection_class=collection_class)

    @classmethod
    def get_relationships(cls) -> dict[str, Relationship[Any]]:
        """Gets a mapping from class field names to `sqlalchemy.orm.Relationship` objects.

        Returns:
            Dict from class field names to `Relationship` objects."""
        relationships: dict[str, Relationship[Any]] = {}
        for fld in fields(cls):  # type: ignore[arg-type]
            if (val := cls._get_relationship_for_field(fld)) is not None:
                relationships[fld.name] = val
        return relationships

    @classmethod
    def create_table(cls, bind: Bind, *, check: bool = False) -> None:
        """Creates the SQL table backing this class.

        Args:
            bind: `sqlalchemy.Engine` or `sqlalchemy.Connection` establishing the SQL connection
            check: if the table already exists, do nothing if `True` and error if `False`

        Raises:
            ValueError: if no table is registered on the class"""
        if cls.__table__ is None:
            raise ValueError(f'no table has been mapped for {cls.__name__}')
        cls.__table__.create(bind, checkfirst=check)

    @classmethod
    def drop_table(cls, bind: Bind, *, check: bool = False) -> None:
        """Drops the SQL table backing this class.

        Args:
            bind: `sqlalchemy.Engine` or `sqlalchemy.Connection` establishing the SQL connection
            check: if the table does not exist, do nothing if `True` and error if `False`

        Raises:
            ValueError: if no table is registered on the class"""
        if cls.__table__ is None:
            raise ValueError(f'no table has been mapped for {cls.__name__}')
        cls.__table__.drop(bind, checkfirst=check)


##########################
# BULK TABLE CREATE/DROP #
##########################

def _get_tables_for_registry(
    registry: Registry,
    tables: Optional[Sequence[type[SQLDataclass] | str | Table]],
) -> Optional[list[Table]]:
    """Helper function which converts a sequence of `SQLDataclass` subclasses, table names, or `Table` objects to a list
    of `Table` objects."""
    if tables is None:
        return None
    table_list: list[Table] = []
    for obj in tables:
        if issubclass_safe(obj, SQLDataclass):
            table = obj.__table__  # type: ignore[union-attr]
            if table is None:
                continue
        elif isinstance(obj, str):
            if obj not in registry.metadata.tables:
                raise ValueError(f'table {obj!r} does not exist in registry')
            table = registry.metadata.tables[obj]
        elif isinstance(obj, Table):
            table = obj
        else:
            raise TypeError(f'invalid table type {type(obj).__name__!r}')
        table_list.append(table)
    return table_list

def create_all_tables(
    bind: Bind,
    registry: Registry = DEFAULT_REGISTRY,
    *,
    tables: Optional[Sequence[type[SQLDataclass] | str | Table]] = None,
    check: bool = True,
) -> None:
    """Creates multiple tables in a registry (by default, all of them).

    Args:
        bind: `sqlalchemy.Engine` or `sqlalchemy.Connection` establishing the SQL connection
        registry: `sqlalchemy.orm.Registry` which has registered the database tables (if omitted, uses
        `fancy_dataclass.sql.DEFAULT_REGISTRY`)
        tables: list of `SQLDataclass` subclasses, table names, or `Table` objects, which should be a subset of the
        registered ones
        check: if a table already exists, do nothing if `True` and error if `False`"""
    table_list = _get_tables_for_registry(registry, tables)
    registry.metadata.create_all(bind, tables=table_list, checkfirst=check)

def drop_all_tables(
    bind: Bind,
    registry: Registry = DEFAULT_REGISTRY,
    *,
    tables: Optional[Sequence[type[SQLDataclass] | str | Table]] = None,
    check: bool = True,
) -> None:
    """Drops multiple tables in a registry (by default, all of them).

    Args:
        bind: `sqlalchemy.Engine` or `sqlalchemy.Connection` establishing the SQL connection
        registry: `sqlalchemy.orm.Registry` which has registered the database tables (if omitted, uses
        `fancy_dataclass.sql.DEFAULT_REGISTRY`)
        tables: list of `SQLDataclass` subclasses, table names, or `Table` objects, which should be a subset of the
        registered ones
        check: if a table does not exist, do nothing if `True` and error if `False`"""
    table_list = _get_tables_for_registry(registry, tables)
    registry.metadata.drop_all(bind, tables=table_list, checkfirst=check)
