from __future__ import annotations

from collections.abc import Callable, Collection, Iterator, Sequence
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
import pickle
from sqlite3 import Connection
from typing import Annotated, Any, Literal, Optional
import warnings

import numpy as np
import pytest
import sqlalchemy
from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Engine,
    Float,
    Integer,
    PickleType,
    String,
    Table,
    UniqueConstraint,
    create_engine,
    event,
    select,
    text,
)
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
import sqlalchemy.orm
from sqlalchemy.orm import Session, relationship, sessionmaker
from sqlalchemy.pool import ConnectionPoolEntry
import sqlalchemy.sql.sqltypes
from typing_extensions import Doc

from fancy_dataclass.sql import (
    DEFAULT_REGISTRY,
    SQLDataclass,
    SQLDataclassFieldSettings,
    _get_tables_for_registry,
    create_all_tables,
    drop_all_tables,
)
from fancy_dataclass.utils import TypeLike


####################
# HELPER FUNCTIONS #
####################

def table_exists(engine: Engine, table_name: str) -> bool:
    """Returns True if the given engine has a table with the given name."""
    return sqlalchemy.inspect(engine).has_table(table_name)

def check_tables_exist(engine: Engine, tables: dict[str, bool]) -> None:
    """Checks whether certain tables exist or do not for the given engine."""
    for (table_name, exists) in tables.items():
        assert table_exists(engine, table_name) == exists

def get_column_names(cls: type[SQLDataclass]) -> list[str]:
    """Gets the list of column names for a SQLDataclass type."""
    if cls.__table__ is None:
        return []
    return [column.name for column in cls.__table__.columns]


###################
# EXAMPLE CLASSES #
###################

@dataclass
class Obj:
    """A plain dataclass."""

@dataclass
class _Example(SQLDataclass):
    a: int
    b: float
    c: str
    d: datetime
    e: np.ndarray
    f: dict[str, int]
    g: Obj

@dataclass
class Example(_Example):
    ...

@dataclass
class ExampleWithExtra(
    _Example,
    sql_extra_columns={'h': Column('h', Integer, primary_key=True), 'i': Column('i', String())},
):
    ...

@dataclass
class ExampleExclude(SQLDataclass):
    x: int
    y: int = field(metadata={'sql_exclude': True})

@dataclass
class MetaFields(SQLDataclass):
    a: int = field(metadata={'sql_column_type': Integer()})
    b: str = field(metadata={'sql_column_type': String})
    c: dict[str, Any] = field(metadata={'sql_column_type': JSON})

@dataclass
class Container(SQLDataclass):
    example: Example
    tag: str = 'tag'

# top-level SQLDataclass subclasses
_GLOBAL_SQL_TABLE_NAMES = {cls.__table__.name for cls in [  # type: ignore[attr-defined]
    _Example,
    Example,
    ExampleWithExtra,
    ExampleExclude,
    MetaFields,
    Container,
]}


############
# FIXTURES #
############

@pytest.fixture
def sqlite_engine(tmpdir: Path) -> Iterator[Engine]:
    """Fixture providing a new sqlalchemy engine (in-memory sqlite)."""
    path = f'sqlite:///{tmpdir}/test.sqlite'
    engine = create_engine(path)
    @event.listens_for(engine, 'connect')
    def enable_sqlite_fks(conn: Connection, record: ConnectionPoolEntry) -> None:
        cursor = conn.cursor()
        cursor.execute('PRAGMA foreign_keys=ON')
        cursor.close()
    yield engine
    engine.dispose()  # explicitly close pooled connections

@pytest.fixture(autouse=True)
def clear_registry() -> Iterator[None]:
    """After each test, clears the registry of all SQLDataclass subclasses except for the top-level global ones.
    This prevents duplicate table names defined in different tests from interfering with each other."""
    try:
        yield
    finally:
        for (name, table) in dict(DEFAULT_REGISTRY.metadata.tables).items():
            if name not in _GLOBAL_SQL_TABLE_NAMES:
                DEFAULT_REGISTRY.metadata.remove(table)

@pytest.fixture
def session(sqlite_engine: Engine) -> Iterator[Session]:
    """Fixture providing a new sqlalchemy session."""
    DEFAULT_REGISTRY.metadata.create_all(sqlite_engine)
    SessionLocal = sessionmaker(bind=sqlite_engine)
    sess = SessionLocal()
    try:
        yield sess
    finally:
        sess.close()


#########
# TESTS #
#########

def _test_sql_round_trip(obj: Any, session: Session) -> None:
    """Tests adding a SQLDataclass object as a row to the database, then loading it back."""
    session.add(obj)
    session.commit()
    with warnings.catch_warnings():
        # sqlalchemy may warn about floating-point error; just ignore this
        warnings.simplefilter('ignore')
        obj2 = session.query(type(obj)).one()
    assert obj == obj2
    assert set(obj.get_columns()).issubset(set(get_column_names(type(obj))))

def test_frozen_dataclass_invalid() -> None:
    """Tests that we cannot even declare a frozen dataclass that is a subclass of SQLDataclass."""
    with pytest.raises(TypeError, match='cannot make dataclass with frozen=True when inheriting from SQLDataclass'):
        @dataclass(frozen=True)
        class DCFrozen(SQLDataclass):
            ...

def test_duplicate_class_name() -> None:
    """Tests that creating two SQLDataclass subclasses with the same name results in an error."""
    @dataclass
    class DCDuplicate(SQLDataclass):
        ...
    with pytest.raises(SQLAlchemyError, match="Table 'DCDuplicate' is already defined"):
        @dataclass
        class DCDuplicate(SQLDataclass):
            ...


EXAMPLE_COLS = [
    ('_id', Integer),
    ('a', Integer),
    ('b', Float),
    ('c', String),
    ('d', DateTime),
    ('e', PickleType),
    ('f', PickleType),
    ('g', PickleType)
]


class TestExample:
    """Tests some example SQLDataclass subclasses."""

    @pytest.mark.parametrize(['cls', 'columns'], [
        (Example, EXAMPLE_COLS),
        (ExampleWithExtra, [('h', Integer)] + EXAMPLE_COLS[1:] + [('i', String)]),
        (Container, EXAMPLE_COLS + [('tag', String)]),
        (MetaFields, [('_id', Integer), ('a', Integer), ('b', String), ('c', JSON)]),
    ])
    def test_schema(self, cls: type, columns: list[tuple[str, type]]) -> None:
        """Tests the column types of various SQLDataclasses."""
        actual_columns = [(col.name, col.type) for col in cls.__table__.columns]  # type: ignore[attr-defined]
        assert len(actual_columns) == len(columns)
        for ((name1, tp1), (name2, tp2)) in zip(actual_columns, columns, strict=True):
            assert name1 == name2
            assert isinstance(tp1, tp2)

    def test_example(self, sqlite_engine: Engine, session: Session) -> None:
        """Tests a SQLDataclass with various fields."""
        ex = Example(3, 4.7, 'abc', datetime.now(), np.ones(5), {'a': 1, 'b': 2}, Obj())
        _test_sql_round_trip(ex, session)
        with sqlite_engine.connect() as conn:
            tup = next(iter(conn.execute(text('SELECT * FROM Example'))))
            assert len(tup) == 8
            assert tup[0] == 1
            assert tup[1:4] == (3, 4.7, 'abc')
            # unpickling the raw bytes in the DB produces the original object
            obj = pickle.loads(tup[-1])
            assert obj == ex.g
            with pytest.raises(StopIteration):  # nonexistent table
                _ = next(iter(conn.execute(text('SELECT * FROM ExampleWithExtra'))))

    def test_example_with_extra(self, sqlite_engine: Engine, session: Session) -> None:
        """Tests a SQLDataclass with extra columns defined in the class settings."""
        ex = ExampleWithExtra(3, 4.7, 'abc', datetime.now(), np.ones(5), {'a': 1, 'b': 2}, Obj())
        _test_sql_round_trip(ex, session)
        with sqlite_engine.connect() as conn:
            tup = next(iter(conn.execute(text('SELECT * FROM ExampleWithExtra'))))
            assert len(tup) == 9
            assert tup[0] == 1
            assert tup[1:4] == (3, 4.7, 'abc')
            assert tup[-1] is None

    def test_container(self, session: Session) -> None:
        """Tests a container SQLDataclass which wraps another."""
        ex = Example(3, 4.7, 'abc', datetime.now(), np.ones(5), {'a': 1, 'b': 2}, Obj())
        container = Container(ex)
        _test_sql_round_trip(container, session)


class TestFieldTypes:
    """Tests various field types for SQLDataclass."""

    def test_annotated_type(self) -> None:
        """Tests an Annotated field."""
        @dataclass
        class DCAnnotated(SQLDataclass):
            x: Annotated[int, Doc('x')]
        cols = DCAnnotated.get_columns()
        assert list(cols) == ['x']
        col = cols['x']
        assert col.name == 'x'
        assert type(col.type) is Integer

    def test_literal_type(self) -> None:
        """Tests a Literal field type."""
        # string options
        @dataclass
        class DCLit1(SQLDataclass):
            x: Literal['a', 'b']
        cols = DCLit1.get_columns()
        assert list(cols) == ['x']
        col = cols['x']
        assert col.name == 'x'
        assert type(col.type) is sqlalchemy.sql.sqltypes.Enum
        assert col.type.enums == ['a', 'b']
        # int options (not supported by sqlalchemy by default)
        with pytest.raises(SQLAlchemyError, match="Can't create string-based Enum datatype from non-string values"):
            @dataclass
            class DCLit2(SQLDataclass):
                x: Literal[1, 2]
        # mixed types (also not supported)
        with pytest.raises(SQLAlchemyError, match="Can't create string-based Enum datatype from non-string values"):
            @dataclass
            class DCLit3(SQLDataclass):
                x: Literal['a', 1]


class TestClassSettings:
    """Tests for SQLDataclassSettings."""

    def test_sql_registry_class_attribute(self) -> None:
        """Tests the sql_registry class attribute."""
        assert Example._sql_dataclass_settings().sql_registry is DEFAULT_REGISTRY
        assert Example.sql_registry is DEFAULT_REGISTRY

    def test_sql_table_name(self, sqlite_engine: Engine) -> None:
        """Tests the sql_table_name class setting."""
        table_name = 'custom-table-name'
        @dataclass
        class DCTableName(SQLDataclass, sql_table_name=table_name):
            ...
        table = DCTableName.__table__
        assert isinstance(table, Table)
        assert table.name == table_name
        assert not table_exists(sqlite_engine, table_name)
        assert not table_exists(sqlite_engine, 'DCTableName')
        DCTableName.create_table(sqlite_engine)
        assert table_exists(sqlite_engine, table_name)
        assert not table_exists(sqlite_engine, 'DCTableName')

    def test_sql_table_args(self) -> None:
        """Tests the sql_table_args class setting."""
        def _check_table(cls: type[SQLDataclass]) -> Table:
            table = cls.__table__
            assert isinstance(table, Table)
            assert table.name == cls.__name__
            return table
        comment = 'abc'
        info = {'key': 'val'}
        # dict of kwargs
        @dataclass
        class DCTableArgs1(SQLDataclass, sql_table_args={'info': info, 'comment': comment}):
            ...
        table = _check_table(DCTableArgs1)
        assert table.info == info
        assert table.comment == comment
        # tuple of positional args
        @dataclass
        class DCTableArgs2(SQLDataclass, sql_table_args=(UniqueConstraint('a'), UniqueConstraint('b'))):
            a: int
            b: int
        table = _check_table(DCTableArgs2)
        assert sum(isinstance(cons, UniqueConstraint) for cons in table.constraints) == 2
        # tuple of args where the last one is a dict of kwargs and the rest are positional
        @dataclass
        class DCTableArgs3(
            SQLDataclass,
            sql_table_args=(UniqueConstraint('a'), UniqueConstraint('b'), {'info': info, 'comment': comment})
        ):
            a: int
            b: int
        table = _check_table(DCTableArgs3)
        assert sum(isinstance(cons, UniqueConstraint) for cons in table.constraints) == 2
        assert table.info == info
        assert table.comment == comment
        # invalid UniqueConstraint
        with pytest.raises(SQLAlchemyError, match="no column named 'a' is present"):
            @dataclass
            class DCTableArgs4(SQLDataclass, sql_table_args=(UniqueConstraint('a'),)):
                b: int

    def test_sql_registry_none(self, sqlite_engine: Engine) -> None:
        """Tests the behavior of sql_registry=None."""
        @dataclass
        class DCNoRegistry(SQLDataclass, sql_registry=None):
            x: int
        cls = DCNoRegistry
        assert cls.__table__ is None
        assert 'DCNoRegistry' not in DEFAULT_REGISTRY.metadata.tables
        columns = DCNoRegistry.get_columns()
        assert list(columns) == ['x']
        assert isinstance(columns['x'], Column)
        check_tables_exist(sqlite_engine, {'DCNoRegistry': False})
        with pytest.raises(ValueError, match='no table has been mapped for DCNoRegistry'):
            DCNoRegistry.create_table(sqlite_engine)
        check_tables_exist(sqlite_engine, {'DCNoRegistry': False})
        with pytest.raises(ValueError, match='no table has been mapped for DCNoRegistry'):
            DCNoRegistry.drop_table(sqlite_engine)
        check_tables_exist(sqlite_engine, {'DCNoRegistry': False})

    def test_no_register_parent_class(self, sqlite_engine: Engine) -> None:
        """Tests two ways of registering a child class but not its parent class."""
        registry1 = sqlalchemy.orm.registry()
        @dataclass
        class Parent1:
            key: int = field(metadata={'sql_primary_key': True})
        @dataclass
        class Child1(SQLDataclass, sql_registry=registry1):
            x: int
        assert list(registry1.metadata.tables) == ['Child1']
        assert set(DEFAULT_REGISTRY.metadata.tables).isdisjoint({'Parent1', 'Child1'})
        create_all_tables(sqlite_engine, registry1)
        check_tables_exist(sqlite_engine, {'Parent1': False, 'Child1': True})
        drop_all_tables(sqlite_engine, registry1)
        check_tables_exist(sqlite_engine, {'Parent1': False, 'Child1': False})
        registry2 = sqlalchemy.orm.registry()
        @dataclass
        class Parent2(SQLDataclass, sql_registry=None):
            key: int = field(metadata={'sql_primary_key': True})
        @dataclass
        class Child2(SQLDataclass, sql_registry=registry2):
            x: int
        assert list(registry2.metadata.tables) == ['Child2']
        assert set(DEFAULT_REGISTRY.metadata.tables).isdisjoint({'Parent2', 'Child2'})


class TestFieldSettings:
    """Tests for SQLDataclassFieldSettings."""

    def test_sql_column_name(self, sqlite_engine: Engine, session: Session) -> None:
        """Tests the sql_column_type field setting."""
        # test valid column renaming
        @dataclass
        class DCCustomColName(SQLDataclass):
            x: int = field(metadata={'sql_column_name': 'y'})
        assert get_column_names(DCCustomColName) == ['_id', 'y']
        assert list(DCCustomColName.get_columns()) == ['y']
        obj = DCCustomColName(x=1)
        DCCustomColName.create_table(sqlite_engine)
        _test_sql_round_trip(obj, session)
        # test name conflicts
        with pytest.raises(ValueError, match="duplicate column name 'val'"):
            @dataclass
            class DCConflictingCol1(SQLDataclass):
                val1: int = field(metadata={'sql_column_name': 'val'})
                val2: int = field(metadata={'sql_column_name': 'val'})
        with pytest.raises(ValueError, match="duplicate column name 'val'"):
            @dataclass
            class DCConflictingCol2(SQLDataclass):
                val: int
                val2: int = field(metadata={'sql_column_name': 'val'})

    def test_sql_column_type(self, sqlite_engine: Engine, session: Session) -> None:
        """Tests the sql_column_type field setting."""
        obj = MetaFields(1, 'a', {'key': [0, 'val', {}]})
        _test_sql_round_trip(obj, session)
        with sqlite_engine.connect() as conn:
            rows = list(conn.execute(text('SELECT * FROM MetaFields')))
        assert rows == [(1, 1, 'a', '{"key": [0, "val", {}]}')]
        objs = session.execute(select(MetaFields)).scalars().all()
        assert objs == [obj]

    def test_sql_exclude(self, sqlite_engine: Engine, session: Session) -> None:
        """Tests setting sql_exclude field setting to True."""
        cols = ExampleExclude.get_columns()
        assert list(cols) == ['x']
        for y in range(5):
            obj = ExampleExclude(1, y)
            session.add(obj)
        session.commit()
        # _test_sql_round_trip(obj, session)
        with sqlite_engine.connect() as conn:
            rows = list(conn.execute(text('SELECT * FROM ExampleExclude')))
        assert rows == [(i + 1, 1) for i in range(5)]
        results = session.query(type(obj)).all()
        assert len(results) == 5
        result = results[0]
        assert result.x == 1
        assert not hasattr(result, 'y')


class TestPrimaryKey:
    """Tests for primary keys."""

    @pytest.mark.parametrize('autoincrement', [None, 'auto', False, True])
    @pytest.mark.filterwarnings('ignore:.*Primary key.*')
    def test_autoincrement(self, sqlite_engine: Engine, autoincrement: Optional[str | bool]) -> None:
        """Tests auto-incrementing behavior of a primary key field."""
        metadata: dict[str, Any] = {'sql_primary_key': True}
        if autoincrement is not None:
            metadata['sql_column_kwargs'] = {'autoincrement': autoincrement}
        SessionLocal = sessionmaker(bind=sqlite_engine)
        does_autoincrement = autoincrement is not False
        @dataclass
        class DC(SQLDataclass, sql_registry=sqlalchemy.orm.registry()):
            x: Optional[int] = field(default=None, metadata=metadata)
        DC.create_table(sqlite_engine)
        with SessionLocal() as session:
            obj1 = DC()
            assert obj1.x is None
            session.add(obj1)
            assert obj1.x is None
            if does_autoincrement:
                session.commit()
                # NOTE: object has mutated
                assert obj1.x == 1
                assert session.query(DC).one() == obj1
            else:
                # cannot set None as the primary key value without auto-incrementing
                with pytest.raises(SQLAlchemyError, match='Instance .* has a NULL identity key'):
                    session.commit()
                session.rollback()
                assert obj1.x is None
            obj2 = DC(x=123)
            session.add(obj2)
            session.commit()
            objs = list(session.query(DC).all())
            assert objs[-1] == obj2

    def test_primary_key_ordering(self) -> None:
        """Tests the reordering of columns to put the primary keys first."""
        def _check_columns(cls: type[SQLDataclass], col_is_pk: dict[str, bool]) -> None:
            assert isinstance(cls.__table__, Table)
            assert {column.name : column.primary_key for column in cls.__table__.columns} == col_is_pk
        @dataclass
        class DCPkReorder1(SQLDataclass):
            a: int
            b: int = field(metadata={'sql_primary_key': True})
        _check_columns(DCPkReorder1, {'b': True, 'a': False})
        @dataclass
        class DCPkReorder2(SQLDataclass):
            a: str = field(metadata={'sql_primary_key': True})
            b: int
            c: int = field(metadata={'sql_primary_key': True})
        _check_columns(DCPkReorder2, {'a': True, 'c': True, 'b': False})

    def test_auto_primary_key(self) -> None:
        """Tests the automatic generation of a primary key column when none is specified explicitly."""
        @dataclass
        class DCAutoPK(SQLDataclass):
            x: int
        assert get_column_names(DCAutoPK) == ['_id', 'x']
        with pytest.raises(ValueError, match="no primary key found for 'DCAutoPKNone'"):
            @dataclass
            class DCAutoPKNone(SQLDataclass, sql_auto_primary_key=None):
                x: int
        with pytest.raises(
            ValueError,
            match=(
                "no primary key found for 'DCAutoPKCollision', and could not generate automatic primary key column "
                "with name '_id' since this column already exists"
            )
        ):
            @dataclass
            class DCAutoPKCollision(SQLDataclass):
                _id: str
        @dataclass
        class DCAutoPKNoCollision(SQLDataclass, sql_auto_primary_key='_key'):
            _id: str
        assert get_column_names(DCAutoPKNoCollision) == ['_key', '_id']
        # explicit primary key takes priority over auto-generated one
        @dataclass
        class DCAutoPKIgnored1(SQLDataclass):
            x: int = field(metadata={'sql_primary_key': True})
        assert get_column_names(DCAutoPKIgnored1) == ['x']
        # auto-generated primary key shares a name with an explicit one
        @dataclass
        class DCAutoPKIgnored2(SQLDataclass):
            _id: int = field(metadata={'sql_primary_key': True})
        assert get_column_names(DCAutoPKIgnored2) == ['_id']


class TestTables:
    """Tests for creation and deletion of tables."""

    def test_get_tables_for_registry(self) -> None:
        """Tests the _get_tables_for_registry helper."""
        registry = sqlalchemy.orm.registry()
        assert _get_tables_for_registry(registry, None) is None
        assert _get_tables_for_registry(registry, []) == []
        with pytest.raises(ValueError, match="table 'fake' does not exist in registry"):
            _ = _get_tables_for_registry(registry, ['fake'])
        with pytest.raises(TypeError, match="invalid table type 'int'"):
            _ = _get_tables_for_registry(registry, [0])  # type: ignore[list-item]
        @dataclass
        class DC(SQLDataclass, sql_registry=registry):
            ...
        assert isinstance(DC.__table__, Table)
        assert _get_tables_for_registry(registry, [DC.__table__]) == [DC.__table__]
        assert _get_tables_for_registry(registry, [DC]) == [DC.__table__]
        DC.__table__ = None
        assert _get_tables_for_registry(registry, [DC]) == []

    @pytest.mark.parametrize('check', [False, True])
    def test_create_table(self, sqlite_engine: Engine, check: bool) -> None:
        """Tests the create_table method."""
        exists: Callable[[], bool] = lambda: table_exists(sqlite_engine, 'Example')
        assert not exists()
        Example.create_table(sqlite_engine, check=check)
        assert exists()
        ctx = nullcontext() if check else pytest.raises(SQLAlchemyError, match='table "Example" already exists')
        with ctx:
            Example.create_table(sqlite_engine, check=check)
        assert exists()

    @pytest.mark.parametrize('check', [False, True])
    def test_drop_table(self, sqlite_engine: Engine, check: bool) -> None:
        """Tests the drop_table method."""
        exists: Callable[[], bool] = lambda: table_exists(sqlite_engine, 'Example')
        assert not exists()
        Example.create_table(sqlite_engine, check=check)
        assert exists()
        ctx = nullcontext() if check else pytest.raises(SQLAlchemyError, match='no such table: Example')
        Example.drop_table(sqlite_engine, check=check)
        assert not exists()
        with ctx:
            Example.drop_table(sqlite_engine, check=check)
        assert not exists()

    @pytest.mark.parametrize(['tables', 'check', 'spurious_table', 'resulting_tables'], [
        (
            None,
            True,
            False,
            {'Example': True, 'ExampleWithExtra': True},
        ),
        (
            None,
            False,
            False,
            {'Example': True, 'ExampleWithExtra': True},
        ),
        (
            ['Example'],
            True,
            False,
            {'Example': True, 'ExampleWithExtra': False},
        ),
        (
            [Example],
            True,
            False,
            {'Example': True, 'ExampleWithExtra': False},
        ),
        (
            [Example.__table__],
            True,
            False,
            {'Example': True, 'ExampleWithExtra': False},
        ),
        (
            [Example, 'ExampleWithExtra'],
            True,
            False,
            {'Example': True, 'ExampleWithExtra': True},
        ),
        (
            ['Fake'],
            True,
            True,
            {},
        ),
        (
            ['Example', 'Fake'],
            True,
            True,
            {},
        ),
    ])
    def test_create_all_tables(
        self,
        sqlite_engine: Engine,
        check: bool,
        tables: Optional[list[Any]],
        spurious_table: bool,
        resulting_tables: dict[str, bool],
    ) -> None:
        """Tests the create_all_tables function."""
        ctx = (
            pytest.raises(ValueError, match="table .* does not exist in registry")
            if spurious_table
            else nullcontext()
        )
        with ctx:
            create_all_tables(sqlite_engine, DEFAULT_REGISTRY, tables=tables, check=check)
        check_tables_exist(sqlite_engine, resulting_tables)
        if spurious_table:
            return
        ctx = nullcontext() if check else pytest.raises(SQLAlchemyError, match='table .* already exists')
        with ctx:
            create_all_tables(sqlite_engine, DEFAULT_REGISTRY, tables=tables, check=check)
        check_tables_exist(sqlite_engine, resulting_tables)

    @pytest.mark.parametrize(['tables', 'check', 'spurious_table', 'resulting_tables'], [
        (
            None,
            True,
            False,
            {'Example': False, 'ExampleWithExtra': False},
        ),
        (
            None,
            False,
            False,
            {'Example': False, 'ExampleWithExtra': False},
        ),
        (
            ['Example'],
            True,
            False,
            {'Example': False, 'ExampleWithExtra': True},
        ),
        (
            [Example],
            True,
            False,
            {'Example': False, 'ExampleWithExtra': True},
        ),
        (
            [Example.__table__],
            True,
            False,
            {'Example': False, 'ExampleWithExtra': True},
        ),
        (
            [Example, 'ExampleWithExtra'],
            True,
            False,
            {'Example': False, 'ExampleWithExtra': False},
        ),
        (
            ['Fake'],
            True,
            True,
            {'Example': True, 'ExampleWithExtra': True},
        ),
        (
            ['Example', 'Fake'],
            True,
            True,
            {'Example': True, 'ExampleWithExtra': True},
        ),
    ])
    def test_drop_all_tables(
        self,
        sqlite_engine: Engine,
        tables: Optional[list[Any]],
        check: bool,
        spurious_table: bool,
        resulting_tables: dict[str, bool],
    ) -> None:
        """Tests the drop_all_tables function."""
        create_all_tables(sqlite_engine, DEFAULT_REGISTRY, check=False)
        ctx = (
            pytest.raises(ValueError, match="table .* does not exist in registry")
            if spurious_table
            else nullcontext()
        )
        with ctx:
            drop_all_tables(sqlite_engine, DEFAULT_REGISTRY, tables=tables, check=check)
        check_tables_exist(sqlite_engine, resulting_tables)
        if spurious_table:
            return
        ctx = nullcontext() if check else pytest.raises(SQLAlchemyError, match='no such table')
        with ctx:
            drop_all_tables(sqlite_engine, DEFAULT_REGISTRY, tables=tables, check=check)
        check_tables_exist(sqlite_engine, resulting_tables)


class TestRelationship:
    """Tests for relationships between tables."""

    def test_single_foreign_key_coercion(self) -> None:
        """Tests that a single foreign key in the field settings gets converted to a singleton tuple."""
        key = 'Other._id'
        field_settings = SQLDataclassFieldSettings(sql_foreign_keys=key)  # type: ignore[arg-type]
        assert field_settings.sql_foreign_keys == (key,)
        @dataclass(kw_only=True)
        class DC(SQLDataclass):
            foreign_id: int = field(metadata={'sql_foreign_keys': key})
        assert DC._field_settings('foreign_id', base=SQLDataclass) == field_settings

    def test_init_false_forced(self) -> None:
        """Tests that init=False is set automatically on a relationship field."""
        registry = sqlalchemy.orm.registry()
        @dataclass
        class Parent(SQLDataclass, sql_registry=registry):
            _id: int = field(metadata={'sql_primary_key': True})
        @dataclass(kw_only=True)
        class Child(SQLDataclass, sql_registry=registry):
            _id: int = field(metadata={'sql_primary_key': True})
            parent_id: int = field(metadata={'sql_foreign_keys': ['Parent._id']})
            parent: Parent = field(metadata={'sql_relationship': True})
        assert Child.__dataclass_fields__['_id'].init is True
        assert Child.__dataclass_fields__['parent'].init is False
        child = Child(_id=0, parent_id=0)  # type: ignore[call-arg]
        assert child._id == 0
        assert child.parent_id == 0
        assert child.parent is None

    @pytest.mark.parametrize('string_annotation', [False, True])
    @pytest.mark.parametrize('optional', [False, True])
    @pytest.mark.parametrize('sql_relationship', [
        lambda parent_cls: relationship(parent_cls),
        lambda parent_cls: relationship(parent_cls.__name__),
        lambda parent_cls: relationship(),
        lambda parent_cls: True,
    ])
    def test_many_to_one(
        self,
        sqlite_engine: Engine,
        session: Session,
        string_annotation: bool,
        optional: bool,
        sql_relationship: Callable[[type], Any],
    ) -> None:
        """Tests a many-to-one relationship."""
        registry = sqlalchemy.orm.registry()
        @dataclass
        class Parent(SQLDataclass, sql_registry=registry):
            _id: int = field(metadata={'sql_primary_key': True})
        @dataclass
        class ChildBase:
            _id: int = field(metadata={'sql_primary_key': True})
            parent_id: int = field(metadata={'sql_foreign_keys': ['Parent._id']})
        metadata = {'sql_relationship': sql_relationship(Parent)}
        match (string_annotation, optional):
            case (True, True):
                class _Child(ChildBase, SQLDataclass, sql_registry=registry):
                    parent: Optional['Parent'] = field(init=False, metadata=metadata)  # noqa: UP037
            case (True, False):
                class _Child(ChildBase, SQLDataclass, sql_registry=registry):
                    parent: 'Parent' = field(init=False, metadata=metadata)  # noqa: UP037
            case (False, True):
                class _Child(ChildBase, SQLDataclass, sql_registry=registry):
                    parent: Optional[Parent] = field(init=False, metadata=metadata)
            case (False, False):
                class _Child(ChildBase, SQLDataclass, sql_registry=registry):
                    parent: Parent = field(init=False, metadata=metadata)
        Child = dataclass(_Child)
        create_all_tables(sqlite_engine, registry)
        parent = Parent(_id=0)
        session.add(parent)
        children = [Child(_id=0, parent_id=0), Child(_id=1, parent_id=0)]
        assert children[0].parent is None
        session.add_all(children)
        session.commit()
        children = list(session.query(Child).all())
        assert children[0].parent is parent
        # nonexistent parent
        child = Child(_id=2, parent_id=1)
        assert child.parent is None
        session.add(child)
        with pytest.raises(IntegrityError, match='FOREIGN KEY constraint failed'):
            session.commit()
        session.rollback()
        assert list(session.query(Child).all()) == children
        # missing parent
        child = Child(_id=2, parent_id=None)  # type: ignore[arg-type]
        assert child.parent is None
        session.add(child)
        session.commit()
        assert list(session.query(Child).all()) == children + [child]

    def test_many_to_one_back_populates(self, sqlite_engine: Engine, session: Session) -> None:
        """Tests a bidirectional many-to-one relationship which uses back_populates."""
        registry = sqlalchemy.orm.registry()
        @dataclass
        class Child(SQLDataclass, sql_registry=registry):
            _id: int = field(metadata={'sql_primary_key': True})
            parent_id: int = field(metadata={'sql_foreign_keys': ['Parent._id']})
            # NOTE: must use stringized annotation here since evaluation is eager
            parent: 'Parent' = field(  # noqa: UP037
                init=False,
                metadata={'sql_relationship': relationship(back_populates='children')},
            )
        @dataclass
        class Parent(SQLDataclass, sql_registry=registry):
            _id: int = field(metadata={'sql_primary_key': True})
            children: list[Child] = field(
                init=False,
                metadata={'sql_relationship': relationship('Child', back_populates='parent')},
            )
        create_all_tables(sqlite_engine, registry)
        parent = Parent(_id=0)
        assert parent.children == []
        session.add(parent)
        session.commit()
        assert parent.children == []
        children = [Child(_id=0, parent_id=0), Child(_id=1, parent_id=0)]
        assert all(child.parent is None for child in children)
        assert parent.children == []
        session.add_all(children)
        session.commit()
        assert all(child.parent is parent for child in children)
        assert parent.children == children
        # adding duplicate child does nothing
        session.add(children[0])
        session.commit()
        assert len(session.query(Child).all()) == 2
        assert parent.children == children

    @pytest.mark.parametrize('coll_type', [list, set, Sequence])
    def test_many_to_one_collection_type(self, sqlite_engine: Engine, session: Session, coll_type: TypeLike) -> None:
        """Tests a bidirectional many-to-one relationship which uses back_populates."""
        registry = sqlalchemy.orm.registry()
        @dataclass(unsafe_hash=True)
        class Child(SQLDataclass, sql_registry=registry):
            _id: int = field(metadata={'sql_primary_key': True})
            parent_id: int = field(metadata={'sql_foreign_keys': ['Parent._id']})
        @dataclass
        class ParentBase:
            _id: int = field(metadata={'sql_primary_key': True})
        children_field = field(init=False, metadata={'sql_relationship': True})
        if coll_type is list:
            @dataclass
            class Parent(ParentBase, SQLDataclass, sql_registry=registry):
                children: list[Child] = children_field
        elif coll_type is set:
            @dataclass
            class Parent(ParentBase, SQLDataclass, sql_registry=registry):
                children: set[Child] = children_field
        else:
            assert coll_type is Sequence
            @dataclass
            class Parent(ParentBase, SQLDataclass, sql_registry=registry):
                children: Sequence[Child] = children_field
        create_all_tables(sqlite_engine, registry)
        coll_constructor: Callable[..., Collection[Child]] = list if (coll_type is Sequence) else coll_type
        empty_coll = coll_constructor()
        parent = Parent(_id=0)
        assert parent.children == empty_coll
        session.add(parent)
        session.commit()
        assert parent.children == empty_coll
        children = [Child(_id=0, parent_id=0), Child(_id=1, parent_id=0)]
        assert parent.children == empty_coll
        session.add_all(children)
        session.commit()
        assert parent.children == coll_constructor(children)
        # adding duplicate child does nothing
        session.add(children[0])
        session.commit()
        assert len(session.query(Child).all()) == 2
        assert parent.children == coll_constructor(children)

    def test_homogeneous_many_to_many(self, sqlite_engine: Engine, session: Session) -> None:
        """Tests a homogeneous many-to-many relationship."""
        registry = sqlalchemy.orm.registry()
        @dataclass
        class Friendship(SQLDataclass, sql_registry=registry):
            person_id: int = field(metadata={'sql_primary_key': True, 'sql_foreign_keys': ['Person._id']})
            friend_id: int = field(metadata={'sql_primary_key': True, 'sql_foreign_keys': ['Person._id']})
        @dataclass
        class Person(SQLDataclass, sql_registry=registry):
            _id: int = field(metadata={'sql_primary_key': True})
            friends: list['Person'] = field(  # noqa: UP037
                init=False,
                metadata={
                    'sql_relationship': relationship(
                        secondary=Friendship.__table__,
                        primaryjoin='Person._id == Friendship.person_id',
                        secondaryjoin='Person._id == Friendship.friend_id',
                    )
                },
            )
        create_all_tables(sqlite_engine, registry)
        persons = [Person(_id=i) for i in range(3)]
        session.add_all(persons)
        session.commit()
        def _add_friendship(id1: int, id2: int) -> None:
            session.add_all([Friendship(id1, id2), Friendship(id2, id1)])
            session.commit()
        _add_friendship(0, 1)
        _add_friendship(0, 2)
        assert persons[0].friends == persons[1:]
        assert persons[1].friends == [persons[0]]
        assert persons[2].friends == [persons[0]]
        _add_friendship(1, 2)
        assert persons[0].friends == persons[1:]
        assert persons[1].friends == [persons[0], persons[2]]
        assert persons[2].friends == [persons[0], persons[1]]
