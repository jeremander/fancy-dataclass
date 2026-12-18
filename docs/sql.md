<!-- markdownlint-disable MD046 MD052 -->

The [`SQLDataclass`][fancy_dataclass.sql.SQLDataclass] mixin provides SQL [ORM](https://en.wikipedia.org/wiki/Object–relational_mapping) (Object-Relational Mapping) functionality to a dataclass. This uses the [SQLAlchemy](https://www.sqlalchemy.org) library under the hood.

A custom class inheriting from `SQLDataclass` will automatically register a [`sqlalchemy.Table`](https://docs.sqlalchemy.org/en/21/core/metadata.html#sqlalchemy.schema.Table), after which you can use it to perform database [CRUD](https://en.wikipedia.org/wiki/Create,_read,_update_and_delete) operations in the typical SQLAlchemy way. You can also define constraints and relationships on the tables after they are registered.

Since SQLAlchemy is backend-agnostic, you can use `SQLDataclass` with many popular SQL backends such as SQLite, MySQL, and PostgreSQL.

See the SQLAlchemy documentation on how to set up [engines](https://docs.sqlalchemy.org/en/21/core/engines.html) and [sessions](https://docs.sqlalchemy.org/en/21/orm/session_basics.html).

## Usage Example

Define a `SQLDataclass` corresponding to a SQL table.

```python
from dataclasses import dataclass, field

from fancy_dataclass.sql import SQLDataclass, create_all_tables
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@dataclass
class Employee(SQLDataclass):
    first_name: str
    last_name: str
    # set _id as primary key, which will auto-increment if omitted
    _id: int = field(default=None, metadata={'sql_primary_key': True})

# create sqlalchemy engine
engine = create_engine('sqlite:///:memory:')
# create all SQLDataclass tables using the default registry
create_all_tables(engine)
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

Another library designed for this purpose is [sqlmodel](https://sqlmodel.tiangolo.com), built around `pydantic`. In contrast, `fancy_dataclass` builds around the standard library dataclass infrastructure.

### Class and Field Settings

You may customize the behavior of a `SQLDataclass` subclass by passing keyword arguments upon inheritance (see [mixin class settings](mixin.md#class-settings)). See [`SQLDataclassSettings`][fancy_dataclass.sql.SQLDataclassSettings] for the full list of settings. For field-specific settings, see [`SQLDataclassFieldSettings`][fancy_dataclass.sql.SQLDataclassFieldSettings].

### Registering a Table

When subclassing `SQLDataclass` you may provide a `sql_registry` class setting indicating the [`sqlalchemy.orm.registry`](https://docs.sqlalchemy.org/en/21/orm/mapping_api.html#sqlalchemy.orm.registry) to use. Most of the time you can omit this, which will use the default registry. Upon inheritance, the class will populate its `__table__` attribute with a [`sqlalchemy.Table`](https://docs.sqlalchemy.org/en/21/core/metadata.html#sqlalchemy.schema.Table) object linking it to a SQL table. The name of the table will be the same as the class name by default, but you can override it by passing an additional `sql_table_name` parameter in the class settings.

Note that registering a table with a class does not actually *create* the table in the database. To create all tables which have been registered, you must call `create_all_tables(engine)`. This [function][fancy_dataclass.sql.create_all_tables] also takes additional parameters like a registry or a list of specific tables to create.

### Field Mapping

Registering a `SQLDataclass` will create a table from the dataclass where each field corresponds to a column. The type of each field is mapped to a corresponding `sqlalchemy` [column type](https://docs.sqlalchemy.org/en/21/core/type_basics.html):

| Standard type | Column Type |
| --- | --- |
| `str`      | [`String`](https://docs.sqlalchemy.org/en/21/core/type_basics.html#sqlalchemy.types.String) |
| `bool`     | [`Boolean`](https://docs.sqlalchemy.org/en/21/core/type_basics.html#sqlalchemy.types.Boolean) |
| `int`      | [`Integer`](https://docs.sqlalchemy.org/en/21/core/type_basics.html#sqlalchemy.types.Integer) |
| `float`    | [`Double`](https://docs.sqlalchemy.org/en/21/core/type_basics.html#sqlalchemy.types.Double) |
| `bytes`    | [`LargeBinary`](https://docs.sqlalchemy.org/en/21/core/type_basics.html#sqlalchemy.types.LargeBinary) |
| `datetime` | [`DateTime`](https://docs.sqlalchemy.org/en/21/core/type_basics.html#sqlalchemy.types.DateTime) |
| ...        | ... |
| Unknown    | [`PickleType`](https://docs.sqlalchemy.org/en/21/core/type_basics.html#sqlalchemy.types.PickleType) |

The last case is a catch-all where Python objects not captured by one of the recognized data types can instead be pickled (serialized to bytes) and stored in the database, then unpickled when loaded back.

At present, the data types above are the only ones supported by automatic mapping.

### Customizing Columns

You may sometimes want finer control of the column types. You can configure them manually in the dataclass field metadata (see [field settings][fancy_dataclass.sql.SQLDataclassFieldSettings]). Namely, `sql_column_type` sets the `sqlalchemy.Column` subtype, and `sql_column_kwargs` sets a dictionary of keyword arguments to be passed to the constructor.

To exclude a dataclass field from inclusion as a table column, you can set `sql_exclude` to `True`. It is recommended to set a default value for such a field, or else the value will be missing when trying to load a row from the database, triggering a `TypeError` upon construction of the object.

To include extra columns beyond the ones defined as dataclass fields, you can pass a dictionary of `sql_extra_columns` in the class settings, mapping from column names to `sqlalchemy.Column` objects. These columns will be stored in the database but will be excluded when loading rows from the table as model objects.

### Primary Keys

Every SQL table mapped by a `SQLDataclass` must have at least one *primary key*. This can be either one or more explicit dataclass fields, or an implicit (hidden) one.

For the explicit case, you can set `sql_primary_key` to `True` in the field settings. This was done in the `Employee` example from earlier.

To make the column implicit, simply omit a primary key field, and an auto-incrementing integer primary key column will be created automatically with the name `"_id"`. Example:

```python
@dataclass
class Employee(SQLDataclass):
    first_name: str
    last_name: str
```

The table will have an `_id` column (which can in fact be referenced as a foreign key when performing joins), but the value will not be stored in `Employee` objects themselves.

It is often useful to have "auto-increment" behavior for integer primary keys, so that the database will populate the value automatically upon insertion. A field can specify auto-increment behavior by setting `autoincrement` in the `sql_column_kwargs` field setting. The default setting is `"auto"`, which per the [documentation](https://docs.sqlalchemy.org/en/21/core/metadata.html#sqlalchemy.schema.Column.params.autoincrement) will set a field's semantics to auto-increment if its column type is INTEGER and it is the only primary key column in the table.

### Relationships

As `SQLDataclass` is built on `sqlalchemy`, it is possible to set up [relationships](https://docs.sqlalchemy.org/en/21/tutorial/orm_related_objects.html#tutorial-orm-related-objects) between tables.

The code below shows an example of a many-to-one relationship between two tables, `Employee` and `Department`. Relationship fields are specified as ordinary dataclass fields with the `sql_relationship` field setting set to a `sqlalchemy.orm.relationship` object where the table name can be omitted (it is inferred from the field type). `sql_relationship` can also be set to `True` to use the default settings. In this example we use an explicit `relationship` in order to specify `back_populates` to link `Employee`s and `Department`s together.

```python
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from fancy_dataclass.sql import SQLDataclass, create_all_tables
from sqlalchemy import create_engine
from sqlalchemy.orm import relationship, sessionmaker


@dataclass
class Employee(SQLDataclass):
    name: str
    _id: Optional[int] = field(
        default=None,
        metadata={'sql_primary_key': True},
    )
    department_id: Optional[int] = field(
        default=None,
        metadata={'sql_foreign_keys': ['Department._id']},
    )
    department: 'Department' = field(
        init=False,
        metadata={'sql_relationship': relationship(back_populates='employees')},
    )

@dataclass
class Department(SQLDataclass):
    name: str
    _id: Optional[int] = field(
        default=None,
        metadata={'sql_primary_key': True},
    )
    employees: list[Employee] = field(
        init=False,
        metadata={'sql_relationship': relationship(back_populates='department')},
    )
```

For the relationship to work here, the `Employee` class also needs a *foreign key* field pointing to `Department`, declared with the `sql_foreign_keys` field setting. The syntax for the foreign key is `[TABLE_NAME].[COLUMN_NAME]`. A field can have multiple foreign keys (though one is the most common), which can be provided in a list.

!!! warning

    When using SQLite, foreign key constraints are not enforced by default, so you need to execute `PRAGMA foreign_keys=ON` on the connection to activate the constraints. Without this, inserting a row with a nonexistent `department_id` will succeed silently. See [foreign keys](https://www.sqlite.org/foreignkeys.html) for more info.

Note that we also set `init=False` on the relationship fields to exclude them from the constructor. `SQLDataclass` already excludes these fields automatically, so this is not required at runtime. However, static type checkers like [`mypy`](https://mypy.readthedocs.io/en/stable/) cannot see that behavior and would still expect the fields as constructor arguments, so for now `init=False` is needed to keep them happy.

Example of using the classes in practice:

```python
engine = create_engine('sqlite:///:memory:')
create_all_tables(engine)

# create a session
Session = sessionmaker(bind=engine)
session = Session()

# insert data into the tables
hr = Department(name='Human Resources')
marketing = Department(name='Marketing')
finance = Department(name='Finance')

session.add_all([hr, marketing, finance])
# commit now to update the database and populate _ids on the Departments
session.commit()

session.add_all([
    Employee(name='John Smith', department_id=hr._id),
    Employee(name='Jane Doe', department_id=marketing._id),
    Employee(name='Michael Johnson', department_id=finance._id),
    Employee(name='Emily Brown', department_id=hr._id),
    Employee(name='Chris Lee', department_id=marketing._id),
])
session.commit()

# relationship performs an implicit join between Employee and Department tables
for employee in session.query(Employee).all():
    print(f'{employee.name} works in {employee.department.name}')

# Output:
#    John Smith works in Human Resources
#    Jane Doe works in Marketing
#    Michael Johnson works in Finance
#    Emily Brown works in Human Resources
#    Chris Lee works in Marketing

for department in session.query(Department).all():
    employee_names = ', '.join(employee.name for employee in department.employees)
    print(f'{department.name} employees: {employee_names}')

# Output:
#    Human Resources employees: John Smith, Emily Brown
#    Marketing employees: Jane Doe, Chris Lee
#    Finance employees: Michael Johnson

# close the session
session.close()
```
