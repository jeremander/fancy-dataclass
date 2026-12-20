from dataclasses import dataclass, is_dataclass, replace
import gc
import json
import re
import sys
from types import ModuleType
import weakref

import pytest

from fancy_dataclass.dict import DictDataclass
from fancy_dataclass.json import JSONDataclass
from fancy_dataclass.utils import MissingRequiredFieldError, fully_qualified_class_name
from fancy_dataclass.versioned import (
    _VERSIONED_DATACLASS_REGISTRY,
    Version,
    VersionedDataclass,
    _VersionedDataclassGroup,
    _VersionedDataclassRegistry,
    version,
)

from . import raises_field_type_err


@pytest.fixture(autouse=True)
def _clear_registry() -> None:
    """Clears the global VersionedDataclass registry (does this when invoking every test function in this module)."""
    _VERSIONED_DATACLASS_REGISTRY.clear()


def _set_allow_extra_fields(cls: type[DictDataclass], allow_extra_fields: bool) -> None:
    settings = cls._dict_dataclass_settings()
    cls.__settings_map__[DictDataclass] = replace(settings, allow_extra_fields=allow_extra_fields)


def test_versioned_dataclass() -> None:
    """Tests behavior of VersionedDataclass."""
    # explicit version attribute
    class A(VersionedDataclass):
        version = 1
    assert A.version == 1
    a = A()
    assert not is_dataclass(A)
    assert not is_dataclass(a)
    with pytest.raises(TypeError, match='must be called with a dataclass type or instance'):
        _ = a.to_dict()
    @dataclass
    class A(VersionedDataclass):
        version = 1
    assert A.version == 1
    a = A()
    assert is_dataclass(A)
    assert is_dataclass(a)
    assert a.to_dict() == {'version': 1}
    @dataclass
    class B(VersionedDataclass):
        version = 2
        x: str
    b = B('b')
    assert is_dataclass(B)
    assert is_dataclass(b)
    assert b.to_dict() == {'version': 2, 'x': 'b'}
    # version as keyword arg (preferred)
    @dataclass
    class C(VersionedDataclass, version=3):
        x: str
    c = C('c')
    assert c.to_dict() == {'version': 3, 'x': 'c'}
    # negative version is OK
    @dataclass
    class D(VersionedDataclass, version=-1):
        x: str
    d = D('d')
    assert d.to_dict() == {'version': -1, 'x': 'd'}
    # suppress_version=True
    @dataclass
    class E(VersionedDataclass, version=4, suppress_version=True):
        x: str
    e = E('e')
    assert e.to_dict() == {'x': 'e'}
    # tuple version
    @dataclass
    class F(VersionedDataclass, version=(1, 2)):
        ...
    f = F()
    assert f.version == (1, 2)
    # list version
    @dataclass
    class G(VersionedDataclass, version=[2]):
        ...
    g = G()
    assert g.version == [2]
    # string version
    @dataclass
    class H(VersionedDataclass, version='3'):
        ...
    h = H()
    assert h.version == '3'
    @dataclass
    class I(VersionedDataclass, version='3.7'):  # noqa: E742
        ...
    i = I()
    assert i.version == '3.7'

def test_missing_version() -> None:
    """Tests what happens when the version field is missing."""
    with pytest.raises(TypeError, match="must supply a valid version for class 'A'"):
        class A(VersionedDataclass):
            ...

def test_invalid_version() -> None:
    """Tests what happens when the version field is an invalid value."""
    with pytest.raises(TypeError, match="invalid version 1.0 for class 'A'"):
        class A(VersionedDataclass, version=1.0):
            ...
    with pytest.raises(TypeError, match="invalid version '3.' for class 'A'"):
        class A(VersionedDataclass, version='3.'):
            ...
    with pytest.raises(TypeError, match=r"invalid version \(\) for class 'A'"):
        class A(VersionedDataclass, version=()):
            ...
    with pytest.raises(TypeError, match=r"invalid version \[\] for class 'A'"):
        class A(VersionedDataclass, version=[]):
            ...
    with pytest.raises(TypeError, match="must supply a valid version for class 'A'"):
        class A(VersionedDataclass, version=None):
            ...

def test_set_version() -> None:
    """Tests what happens when trying to set the 'version' attribute."""
    @dataclass
    class A(VersionedDataclass, version=1):
        ...
    # NOTE: class-level setting is allowed (for now)
    A.version = 2
    a = A()
    assert a.to_dict() == {'version': 2}
    with pytest.raises(AttributeError, match="cannot assign to field 'version'"):
        a.version = 3  # type: ignore[misc]
    assert a.to_dict() == {'version': 2}

def test_version_decorator() -> None:
    """Tests behavior of the `version` decorator."""
    @version(1)
    @dataclass
    class A:
        ...
    assert issubclass(A, VersionedDataclass)
    a = A()
    assert a.to_dict() == {'version': 1}
    @version(1, suppress_version=True)
    @dataclass
    class B:
        ...
    assert issubclass(B, VersionedDataclass)
    b = B()
    assert b.to_dict() == {}
    with pytest.raises(TypeError, match='C is not a dataclass'):
        @version(1)
        class C:
            ...
    with pytest.raises(TypeError, match="missing 1 required positional argument: 'version'"):
        @version()  # pyrefly: ignore[missing-argument]
        @dataclass  # pragma: no cover
        class D:
            ...

def test_from_dict_same_version() -> None:
    """Tests behavior of `from_dict` when the version is consistent."""
    @version(1)
    @dataclass
    class A:
        x: str
    a = A('a')
    assert issubclass(A, VersionedDataclass)
    assert A.from_dict({'version': 1, 'x': 'a'}) == a
    assert A.from_dict({'x': 'a'}) == a
    # missing required field
    with pytest.raises(MissingRequiredFieldError, match="'x' field is required"):
        assert A.from_dict({'version': 1}) == a
    with pytest.raises(MissingRequiredFieldError, match="'x' field is required"):
        assert A.from_dict({}) == a
    # extraneous field gets ignored
    assert A.from_dict({'version': 1, 'x': 'a', 'y': 5}) == a
    assert A.from_dict({'x': 'a', 'y': 5}) == a

def test_versioned_dataclass_group() -> None:
    """Tests behavior of `_VersionedDataclassGroup`."""
    group = _VersionedDataclassGroup('A')
    assert group.name == 'A'
    assert group.class_by_version == {}
    assert group.version_by_class == {}
    for ver in [None, 1]:
        with pytest.raises(ValueError, match="no class registered with name 'A'"):
            group.get_class(version=ver)
    # register non-VersionedDataclass
    class A:
        ...
    with pytest.raises(TypeError, match='class must be a subclass of VersionedDataclass'):
        group.register_class(A, 1)  # pyrefly: ignore[bad-argument-type]
    # register class with the wrong name
    class B(VersionedDataclass, version=1):
        ...
    with pytest.raises(TypeError, match="mismatch between group name 'A' and class name 'B'"):
        group.register_class(B, 1)
    class A(VersionedDataclass, version=1):
        ...
    A_v1 = A
    assert issubclass(A_v1, VersionedDataclass)
    group.register_class(A_v1, 1)
    assert group.class_by_version == {(1,): A_v1}
    assert group.version_by_class == {A_v1: (1,)}
    assert group.get_class(1) is A_v1
    assert group.get_class(None) is A_v1
    with pytest.raises(ValueError, match="no class registered with name 'A', version 2"):
        _ = group.get_class(2)
    # register same class again
    with pytest.raises(TypeError, match="class already registered with name 'A', version 1: .*A"):
        group.register_class(A_v1, 1)
    with pytest.raises(TypeError, match='class .* is already registered with version 1'):
        group.register_class(A_v1, 2)
    # register another class
    class A(VersionedDataclass, version=2):
        ...
    A_v2 = A
    with pytest.raises(TypeError, match="class already registered with name 'A', version 1: .*A"):
        group.register_class(A_v2, 1)
    group.register_class(A_v2, 2)
    assert group.class_by_version == {(1,): A_v1, (2,): A_v2}
    assert group.version_by_class == {A_v1: (1,), A_v2: (2,)}
    assert group.get_class(1) is A_v1
    assert group.get_class(2) is A_v2
    assert group.get_class(None) is A_v2
    with pytest.raises(ValueError, match="no class registered with name 'A', version 3"):
        _ = group.get_class(3)

def test_versioned_dataclass_registry() -> None:
    """Tests behavior of `_VersionedDataclassRegistry`."""
    reg = _VersionedDataclassRegistry()
    assert reg.groups_by_name == {}
    for ver in [None, 1]:
        with pytest.raises(ValueError, match="no class registered with name 'A'"):
            reg.get_class('A', version=ver)
    with pytest.raises(TypeError, match='class must be a subclass of VersionedDataclass'):
        reg.register_class(int, 1)  # pyrefly: ignore[bad-argument-type]
    class A(VersionedDataclass, version=-1):
        ...
    A_v1 = A
    reg.register_class(A_v1, 1)
    assert reg.groups_by_name == {'A': _VersionedDataclassGroup('A', {Version(1): A_v1}, {A_v1: Version(1)})}
    for ver in [None, 1]:
        assert reg.get_class('A', version=ver) is A_v1
    with pytest.raises(ValueError, match="no class registered with name 'B'"):
        reg.get_class('B', version=None)
    class A(VersionedDataclass, version=2):
        ...
    A_v2 = A
    reg.register_class(A_v2, 2)
    assert reg.groups_by_name == {
        'A': _VersionedDataclassGroup('A', {Version(1): A_v1, Version(2): A_v2}, {A_v1: Version(1), A_v2: Version(2)}),
    }
    assert reg.get_class('A', version=1) is A_v1
    assert reg.get_class('A', version=2) is A_v2
    assert reg.get_class('A', version=None) is A_v2

def test_global_versioned_dataclass_registry() -> None:
    """Tests behavior of the global `_VERSIONED_DATACLASS_REGISTRY`."""
    reg = _VERSIONED_DATACLASS_REGISTRY
    assert reg.groups_by_name == {}
    for ver in [None, 1]:
        with pytest.raises(ValueError, match="no class registered with name 'A'"):
            reg.get_class('A', version=ver)
    @dataclass
    class A(VersionedDataclass, version=0):
        ...
    A_v0 = A
    assert reg.groups_by_name == {'A': _VersionedDataclassGroup('A', {Version(0): A_v0}, {A_v0: Version(0)})}
    assert reg.get_class('A', version=0) is A_v0
    assert reg.get_class('A') is A_v0
    with pytest.raises(TypeError, match="class already registered with name 'A', version 0: .*A"):
        @dataclass
        class A(VersionedDataclass, version=0):
            ...
    @version(5)
    @dataclass
    class A:
        ...
    A_v5 = A
    assert issubclass(A_v5, VersionedDataclass)
    assert reg.groups_by_name == {
        'A': _VersionedDataclassGroup('A', {Version(0): A_v0, Version(5): A_v5}, {A_v0: Version(0), A_v5: Version(5)}),
    }
    assert reg.get_class('A', version=5) is A_v5
    assert reg.get_class('A') is A_v5
    # simulate importing from a module
    src1 = """
from dataclasses import dataclass
from fancy_dataclass.versioned import VersionedDataclass
@dataclass
class A(VersionedDataclass, version=1):
    ...
    """
    mod1 = ModuleType('mod1')
    exec(src1, mod1.__dict__)  # noqa: S102
    A_v1 = reg.get_class('A', 1)
    assert issubclass(A_v1, VersionedDataclass)
    assert A_v1.__module__ == 'mod1'
    assert fully_qualified_class_name(A_v1) == 'mod1.A'
    mod2 = ModuleType('mod2')
    with pytest.raises(TypeError, match="class already registered with name 'A', version 1: mod2.A"):
        exec(src1, mod2.__dict__)  # noqa: S102
    src2 = """
from dataclasses import dataclass
from fancy_dataclass.versioned import version
@version(2)
@dataclass
class A:
    ...
    """
    exec(src2, mod2.__dict__)  # noqa: S102
    A_v2 = reg.get_class('A', 2)
    assert issubclass(A_v2, VersionedDataclass)
    assert A_v2.__module__ == 'mod2'
    assert fully_qualified_class_name(A_v2) == 'mod2.A'

def test_alternate_version_types() -> None:
    """Tests duplication checking of versions with different types."""
    @dataclass
    class A(VersionedDataclass, version=1):
        ...
    assert A().version == 1
    with pytest.raises(TypeError, match="class already registered with name 'A', version 1"):
        @dataclass
        class A(VersionedDataclass, version=(1,)):
            ...
    with pytest.raises(TypeError, match="class already registered with name 'A', version 1"):
        @dataclass
        class A(VersionedDataclass, version=Version(1)):
            ...
    with pytest.raises(TypeError, match="class already registered with name 'A', version 1"):
        @dataclass
        class A(VersionedDataclass, version='1'):
            ...
    @dataclass
    class B(VersionedDataclass, version=(1,)):
        ...
    assert B().version == (1,)
    @dataclass
    class A(VersionedDataclass, version=(1, 0)):  # this is *not* the same as 1 or (1,)
        ...
    assert A().version == (1, 0)
    with pytest.raises(TypeError, match="class already registered with name 'A', version 1.0"):
        @dataclass
        class A(VersionedDataclass, version=Version((1, 0))):
            ...
    with pytest.raises(TypeError, match="class already registered with name 'A', version 1.0"):
        @dataclass
        class A(VersionedDataclass, version='1.0'):
            ...

def test_migrate() -> None:
    """Tests migration behavior."""
    @version(1)
    @dataclass
    class A:
        x: int
    A1 = A
    a1 = A(1)
    # version 2 adds a field
    @version(2)
    @dataclass
    class A:
        x: int
        y: str = 'a'
    A2 = A
    a2 = A(2, '2')
    # version 3 renames a field from version 2
    @version(3)
    @dataclass
    class A:
        x: int
        z: str = 'a'
    A3 = A
    # version 4 subtracts a field
    @version(4)
    @dataclass
    class A:
        x: int
    A4 = A
    a4 = A(4)
    # version 1 migration
    assert a1.migrate(version=1) is a1
    assert isinstance(a1.migrate(version=2), A2)
    assert a1.migrate(version=2) == A2(1, 'a')
    assert isinstance(a1.migrate(version=3), A3)
    assert a1.migrate(version=3) == A3(1, 'a')
    for ver in [4, None]:
        assert isinstance(a1.migrate(version=ver), A4)
        assert a1.migrate(version=ver) == A4(1)
    # version 2 migration
    assert isinstance(a2.migrate(version=1), A1)
    assert a2.migrate(version=1) == A1(2)
    assert a2.migrate(version=2) is a2
    assert isinstance(a2.migrate(version=3), A3)
    assert a2.migrate(version=3) == A3(2, 'a')
    for ver in [4, None]:
        assert isinstance(a2.migrate(version=ver), A4)
        assert a2.migrate(version=ver) == A4(2)
    # version 4 migration
    assert isinstance(a4.migrate(version=1), A1)
    assert a4.migrate(version=1) == A1(4)
    assert isinstance(a4.migrate(version=2), A2)
    assert a4.migrate(version=2) == A2(4, 'a')
    for ver in [4, None]:
        assert a4.migrate(version=ver) is a4  # type: ignore[union-attr]
    # remove required field
    @version(5)
    @dataclass
    class A:
        ...
    A5 = A
    a5 = A()
    for obj in [a1, a2, a4]:
        assert isinstance(obj, VersionedDataclass)
        assert isinstance(obj.migrate(version=5), A5)
        assert obj.migrate(version=5) == a5
        with pytest.raises(MissingRequiredFieldError, match="'x' field is required"):
            _ = a5.migrate(version=obj.version)
    with pytest.raises(ValueError, match="no class registered with name 'A', version 6"):
        _ = a5.migrate(version=6)

def test_migrate_nested() -> None:
    """Tests migration of nested VersionedDataclass types."""
    @version(1)
    @dataclass
    class Inner:
        ...
    Inner1 = Inner
    @version(1)
    @dataclass
    class Outer:
        inner: Inner
    Outer1 = Outer
    @version(2)
    @dataclass
    class Inner:
        ...
    Inner2 = Inner
    @version(2)
    @dataclass
    class Outer:
        inner: Inner
    Outer2 = Outer
    obj1 = Outer1(Inner1())
    obj2 = Outer2(Inner2())
    assert obj1.to_dict() == {'version': 1, 'inner': {'version': 1}}
    assert obj2.to_dict() == {'version': 2, 'inner': {'version': 2}}
    assert obj1 != obj2
    obj12 = obj1.migrate()
    assert isinstance(obj12, Outer2)
    assert isinstance(obj12.inner, Inner2)
    assert obj12 == obj2

def test_from_dict() -> None:
    """Tests behavior of `VersionedDataclass.from_dict`."""
    @version(1)
    @dataclass
    class A:
        x: int
        y: str = 'a'
    A1 = A
    a1 = A1(1)
    d1 = {'version': 1, 'x': 1}
    @version(2)
    @dataclass
    class A:
        x: int
        y: str = 'b'
        z: float = 3.14
    A2 = A
    a2 = A2(2, z=7.0)
    d2 = {'version': 2, 'x': 2, 'z': 7.0}
    @version(3)
    @dataclass
    class A:
        x: int
        y: int = 123
    A3 = A
    a3 = A3(3)
    d3 = {'version': 3, 'x': 3}
    @dataclass
    class A(VersionedDataclass, validate=False, version=4):
        x: int
        y: str = 'a'
    A4 = A
    assert a1.to_dict() == d1
    assert issubclass(A1, DictDataclass)
    assert issubclass(A2, DictDataclass)
    assert issubclass(A3, DictDataclass)
    assert issubclass(A4, DictDataclass)
    for cls in [A1, A2, A3, A4]:
        for allow_extra in [False, True]:
            _set_allow_extra_fields(cls, allow_extra)
            assert cls.from_dict(d1) == a1
            assert cls.from_dict(d2) == a2
            assert cls.from_dict(d3) == a3
    for allow_extra in [False, True]:
        _set_allow_extra_fields(A1, allow_extra)
        assert A1.from_dict(d1, migrate=True) == a1
        assert A1.from_dict(d2, migrate=True) == A1(x=2, y='b')  # pyrefly: ignore[unexpected-keyword]
        # type of y is wrong after migration
        with raises_field_type_err(A1, 'y', str, 123):
            _ = A1.from_dict(d3, migrate=True)
    _set_allow_extra_fields(A1, True)
    assert A1.from_dict({'version': 1, 'x': 1, 'z': 7.0}, migrate=True) == A1(x=1, y='a')  # pyrefly: ignore[unexpected-keyword]
    _set_allow_extra_fields(A1, False)
    with pytest.raises(ValueError, match=re.escape("unknown dict fields for A: ['z']")):
        _ = A1.from_dict({'version': 1, 'x': 1, 'z': 7.0}, migrate=True)
    for allow_extra in [False, True]:
        _set_allow_extra_fields(A2, allow_extra)
        assert A2.from_dict(d1, migrate=True) == A2(x=1, y='a', z=3.14)  # pyrefly: ignore[unexpected-keyword]
        assert A2.from_dict(d2, migrate=True) == a2
        with raises_field_type_err(A2, 'y', str, 123):
            _ = A2.from_dict(d3, migrate=True)
    for allow_extra in [False, True]:
        _set_allow_extra_fields(A3, allow_extra)
        with raises_field_type_err(A3, 'y', int, 'a'):
            _ = A3.from_dict(d1, migrate=True)
        with raises_field_type_err(A3, 'y', int, 'b'):
            _ = A3.from_dict(d2, migrate=True)
        assert A3.from_dict(d3, migrate=True) == a3
    for allow_extra in [False, True]:
        _set_allow_extra_fields(A4, allow_extra)
        assert A4.from_dict(d1, migrate=True) == A4(x=1, y='a')
        assert A4.from_dict(d2, migrate=True) == A4(x=2, y='b')
        assert A4.from_dict(d3, migrate=True) == A4(x=3, y=123)  # pyrefly: ignore[bad-argument-type]
    # TODO: error when allow_extra=False

def test_json() -> None:
    """Tests behavior of JSON conversion."""
    @version(1)
    @dataclass
    class A(JSONDataclass, store_type='off'):
        x: int
    A1 = A
    a1 = A1(1)
    @version(2)
    @dataclass
    class A(JSONDataclass, store_type='off'):
        x: int
        y: str
    A2 = A
    a2 = A2(1, 'a')
    s1 = a1.to_json_string()
    assert s1 == json.dumps({'version': 1, 'x': 1})
    s2 = a2.to_json_string()
    assert s2 == json.dumps({'version': 2, 'x': 1, 'y': 'a'})
    assert A1.from_json_string(s1) == a1
    assert A1.from_json_string(s1, migrate=True) == a1
    assert A1.from_json_string(s2) == a2
    assert A1.from_json_string(s2, migrate=True) == a1
    assert A2.from_json_string(s2) == a2
    assert A2.from_json_string(s2, migrate=True) == a2
    assert A2.from_json_string(s1) == a1
    with pytest.raises(MissingRequiredFieldError, match="'y' field is required"):
        _ = A2.from_json_string(s1, migrate=True)
    d = {'version': 3, 'x': 1}
    with pytest.raises(ValueError, match="no class registered with name 'A', version 3"):
        _ = A1.from_json_string(json.dumps(d))

def test_refs() -> None:
    """Tests that weak references to classes in the global version registry are dropped as expected."""
    @version(1)
    @dataclass
    class A:
        ...
    A_ref = weakref.ref(A)
    assert A_ref() is A
    assert sys.getrefcount(A) <= 3
    assert weakref.getweakrefcount(A) == 3
    reg = _VERSIONED_DATACLASS_REGISTRY
    assert len(reg.groups_by_name['A'].class_by_version) == 1
    assert len(reg.groups_by_name['A'].version_by_class) == 1
    # all references to A are weak, so they will get dropped when A is deleted
    del A
    gc.collect()
    assert len(reg.groups_by_name['A'].class_by_version) == 0
    assert len(reg.groups_by_name['A'].version_by_class) == 0
    assert A_ref() is None
