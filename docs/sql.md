<!-- markdownlint-disable MD052 -->

The [`SQLDataclass`][fancy_dataclass.sql.SQLDataclass] mixin provides SQL [ORM](https://en.wikipedia.org/wiki/Object–relational_mapping) (Object-Relational Mapping) functionality to a dataclass. This uses the [SQLAlchemy](https://www.sqlalchemy.org) library under the hood.

After applying the [`register`][fancy_dataclass.sql.register] decorator to a custom dataclass, it will register a [`sqlalchemy.Table`](https://docs.sqlalchemy.org/en/20/core/metadata.html#sqlalchemy.schema.Table), after which you can use the class to perform database [CRUD](https://en.wikipedia.org/wiki/Create,_read,_update_and_delete) operations in the typical SQLAlchemy way. You can also define constraints and relationships on the tables after they are registered.

Since SQLAlchemy is backend-agnostic, you can use `SQLDataclass` with many popular SQL backends such as SQLite, MySQL, and PostgreSQL.

See the SQLAlchemy documentation on how to set up [engines](https://docs.sqlalchemy.org/en/20/core/engines.html) and [sessions](https://docs.sqlalchemy.org/en/20/orm/session_basics.html).

## Usage Example

Define a `SQLDataclass` corresponding to a SQL table.

```python
from dataclasses import dataclass, field

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from fancy_dataclass.sql import DEFAULT_REGISTRY, SQLDataclass, register


@register()  # register dataclass as a table
class Employee(SQLDataclass):
    first_name: str
    last_name: str
    # set _id as primary key, which will auto-increment if omitted
    _id: int = field(default=None, metadata={'sql_primary_key': True})

# create sqlalchemy engine
engine = create_engine('sqlite:///:memory:')
# create all registered tables
DEFAULT_REGISTRY.metadata.create_all(engine)
```

Create a SQLAlchemy session and populate the table.

```python
>>> Session = sessionmaker(bind=engine)
>>> session = Session()
>>> person1 = Employee('John', 'Smith')
>>> person2 = Employee('Jane', 'Doe')
>>> session.add_all([person1, person2])
>>> session.commit()
>>> print(session.query(Employee).all())
[Employee(first_name='John', last_name='Smith', _id=1), Employee(first_name='Jane', last_name='Doe', _id=2)]
```

## Details

The purpose of `SQLDataclass` is to eliminate the boilerplate of having separate types for a data model and its SQL-backed store.

Another library designed for this purpose is [sqlmodel](https://sqlmodel.tiangolo.com), built around `pydantic`. In constrast, `fancy_dataclass` builds around the standard library dataclass infrastructure.

### Registering a Table

In addition to subclassing `SQLDataclass`, you must decorate the class with the [`register`][fancy_dataclass.sql.register] decorator to register an associated table with `sqlalchemy`. The name of the table will be the same as the class name by default, but you can override it by passing `table_name` to `register`.

Decorating a class with `register` applies the `dataclass` decorator automatically, so it is not necessary to use both. However, if you want to set parameters for `dataclass` (e.g. `frozen` or `kw_only`), you must use `dataclass` explicitly.

Note that registering a table does *not* actually create the table in the database. To create all tables which have been registered, you must call `registry.metadata.create_all(engine)`, where `registry` is either `fancy_dataclass.sql.DEFAULT_REGISTRY` or a custom `sqlalchemy.orm.registry` used to register the tables.

### Field Mapping

Registering a `SQLDataclass` will create a table from the dataclass where each field corresponds to a column. The type of each field is mapped to a corresponding `sqlalchemy` [column type](https://docs.sqlalchemy.org/en/13/core/type_basics.html):

| Standard type | Column Type |
| --- | --- |
| `str`      | [`String`][https://docs.sqlalchemy.org/en/13/core/type_basics.html#sqlalchemy.types.String] |
| `bool`     | [`Boolean`][https://docs.sqlalchemy.org/en/13/core/type_basics.html#sqlalchemy.types.Boolean] |
| `int`      | [`Integer`][https://docs.sqlalchemy.org/en/13/core/type_basics.html#sqlalchemy.types.Integer] |
| `float`    | [`Numeric`][https://docs.sqlalchemy.org/en/13/core/type_basics.html#sqlalchemy.types.Numeric] |
| `bytes`    | [`LargeBinary`][https://docs.sqlalchemy.org/en/13/core/type_basics.html#sqlalchemy.types.LargeBinary] |
| `datetime` | [`DateTime`][https://docs.sqlalchemy.org/en/13/core/type_basics.html#sqlalchemy.types.DateTime] |
| Other      | [`PickleType`][https://docs.sqlalchemy.org/en/13/core/type_basics.html#sqlalchemy.types.PickleType] |

The last case is a catch-all where Python objects not captured by one of the recognized data types can instead be pickled (serialized to bytes) and stored in the database, then unpickled when loaded back.

### Customizing Columns

At present, the data types above are the only ones supported by automatic mapping. You may sometimes want finer control of the column types. You can configure them manually in the dataclass field metadata (see [field settings][fancy_dataclass.sql.SQLDataclassFieldSettings]). Namely, `sql_column_type` sets the `sqlalchemy.Column` subtype, and `sql_column_kwargs` sets a dictionary of keyword arguments to be passed to the constructor.

To exclude a dataclass field from inclusion as a table column, you can set `sql_exclude` to `True`. It is recommended to set a default value for such a field, or else the value will be missing when trying to load a row from the database.

To include extra columns beyond the ones defined as dataclass fields, you can pass a dictionary of `extra_columns` to the `register` decorator, mapping from column names to `sqlalchemy.Column` objects. These columns will be stored in the database but will be excluded when loading rows from the table as model objects.

### Primary Keys

Every SQL table must have at least one *primary key*. This can be either one or more explicit dataclass fields, or an implicit (hidden) one.

For the explicit case, you can set `sql_primary_key` to `True` in the field metadata. This was done in the `Employee` example from earlier.

To make the column hidden, simply omit a primary key field, and an auto-incrementing integer primary key column will be created automatically with the name `"_id"`. Example:

```python
@register()
class Employee(SQLDataclass):
    first_name: str
    last_name: str
```

The table will have an `_id` column (which can in fact be referenced as a foreign key when performing joins), but the value will not be stored in `Employee` objects themselves.

### Relationships

<!-- As `SQLDataclass` is built on `sqlalchemy`, it is possible to set up [relationships](https://docs.sqlalchemy.org/en/21/tutorial/orm_related_objects.html#tutorial-orm-related-objects) between tables. -->

🚧 Relationships declarations are not yet supported by `SQLDataclass`, but there are plans to add them.

```python

@register()
class Employee(SQLDataclass):
    name: str
    _id: Optional[int] = field(default=None, metadata={'sql_column_kwargs': {'primary_key': True, 'autoincrement': True}})
    department_id: Optional[int] = field(default=None, metadata={'sql_foreign_keys': ['Department._id']})

@register()
class Department(SQLDataclass):
    name: str
    _id: Optional[int] = field(default=None, metadata={'sql_column_kwargs': {'primary_key': True, 'autoincrement': True}})

# TODO: set up relationship

DEFAULT_REGISTRY.metadata.create_all(engine)

# Create a session
Session = sessionmaker(bind=engine)
session = Session()

# Insert data into the tables
hr = Department(name='Human Resources')
marketing = Department(name='Marketing')
finance = Department(name='Finance')

session.add_all([hr, marketing, finance])
session.commit()

session.add_all([
    Employee(name='John Smith', department_id=hr._id),
    Employee(name='Jane Doe', department_id=marketing._id),
    Employee(name='Michael Johnson', department_id=finance._id),
    Employee(name='Emily Brown', department_id=hr._id),
    Employee(name='Chris Lee', department_id=marketing._id),
])
session.commit()

# Perform a simple join and retrieve data
employees_dept_query = session.query(Employee, Department).join(Department)
for (employee, department) in employees_dept_query:
    print(f'{employee.name} works in {department.name}')

# TODO: use relationship instead of explicit join

# Close the session
session.close()
```

<!-- Necessity of `create_all` -->
