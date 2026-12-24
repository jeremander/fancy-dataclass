from collections.abc import Collection, Iterable, Sequence
from dataclasses import MISSING, InitVar, dataclass, field, make_dataclass
import re
import sys
from typing import Annotated, Any, ClassVar, Optional, TypeAlias, TypeVar

import pytest
from typing_extensions import Doc

from fancy_dataclass.dict import DictDataclass, DictDataclassSettings, StoreTypeMode
from fancy_dataclass.mixin import DataclassMixin
from fancy_dataclass.utils import FieldTypeValidationError, MissingRequiredFieldError
from fancy_dataclass.validate import ValidatedDataclass, ValidatedDataclassSettings

from . import raises_field_type_err


T = TypeVar('T')


@dataclass
class SimpleDC(DictDataclass):
    x: int = 1

@dataclass
class NestedComponentA(DictDataclass):
    a1: int
    a2: float

@dataclass
class NestedComponentB(DictDataclass):
    b1: str
    b2: list[int]

@dataclass
class NestedComposedAB(DictDataclass):
    comp_a: NestedComponentA
    comp_b: NestedComponentB

@dataclass
class NestedList(DictDataclass):
    comps: list[NestedComponentA]

@dataclass
class NestedDict(DictDataclass):
    comps: dict[str, NestedComponentA]

@dataclass
class FlattenedComponentA(DictDataclass):
    a1: int
    a2: float

@dataclass
class FlattenedComponentB(DictDataclass):
    b1: str
    b2: list[int]

@dataclass
class FlattenedComposedAB(DictDataclass, flatten=True):
    comp_a: FlattenedComponentA
    comp_b: FlattenedComponentB

@dataclass
class DCSuppress(DictDataclass, suppress_defaults=False):
    cv1: ClassVar[int] = field(default=0)
    x: int = field(default=1)
    y: int = field(default=2, metadata={'suppress': True})
    z: int = field(default=3, metadata={'suppress': False})

@dataclass
class DCSuppress2(DictDataclass, suppress_defaults=True):
    cv1: ClassVar[int] = field(default=0)
    x: int = field(default=1)
    y: int = field(default=2, metadata={'suppress': True})
    z: int = field(default=3, metadata={'suppress': False})

@dataclass
class DCIterable(DictDataclass):
    xs: Iterable[int]

@dataclass
class DCSequence(DictDataclass):
    xs: Sequence[int]

@dataclass
class DCCollection(DictDataclass):
    xs: Collection[int]


def test_field_key_map_cached() -> None:
    assert NestedComponentA._get_field_key_map_cached() == {'a1': ['a1'], 'a2': ['a2']}
    assert NestedComponentB._get_field_key_map_cached() == {'b1': ['b1'], 'b2': ['b2']}
    assert NestedComposedAB._get_field_key_map_cached() == {'comp_a': ['comp_a'], 'comp_b': ['comp_b']}
    assert NestedList._get_field_key_map_cached() == {'comps': ['comps']}
    assert FlattenedComposedAB._get_field_key_map_cached() == {'comp_a': ['a1', 'a2'], 'comp_b': ['b1', 'b2']}

def _test_dict_round_trip(obj: DictDataclass, d: Optional[dict[str, Any]] = None) -> None:
    if d is None:
        d = obj.to_dict()
    else:
        assert obj.to_dict() == d
    assert type(obj).from_dict(d) == obj

@pytest.mark.parametrize('full', [False, True])
@pytest.mark.parametrize('include_extra', [False, True])
def test_to_dict_extra_kwargs(full: bool, include_extra: bool) -> None:
    """Tests a fake keyword argument passed to to_dict."""
    obj = SimpleDC()
    d = {'x': 1} if full else {}
    kwargs = {'full': full}
    if include_extra:
        kwargs['fake'] = True
        with pytest.raises(
            TypeError,
            match=re.escape("DictDataclassSettings.__init__() got an unexpected keyword argument 'fake'"),
        ):
            _ = obj.to_dict(**kwargs)
    else:
        assert obj.to_dict(**kwargs) == d

def test_init_var() -> None:
    """Tests that InitVar fields are suppressed from the dict."""
    @dataclass
    class DC1(DictDataclass):
        x: int
        y: InitVar[int]
    obj = DC1(1, 2)
    d = {'x': 1}
    assert obj.to_dict() == d
    with pytest.raises(MissingRequiredFieldError, match="'y' field is required"):
        _ = DC1.from_dict(d)
    assert DC1.from_dict({'x': 1, 'y': 2}) == obj
    @dataclass
    class DC2(DictDataclass):
        x: int
        y: InitVar[int] = 2
    _test_dict_round_trip(DC2(1), {'x': 1})
    @dataclass
    class DC3(DictDataclass):
        x: int
        y: int = field(init=False, default=2)
    obj = DC3(1)
    assert obj.y == 2
    _test_dict_round_trip(obj, {'x': 1})

def test_composition_nested() -> None:
    """Tests behavior of nested components."""
    obj = NestedComposedAB(NestedComponentA(3, 4.5), NestedComponentB('b', [1, 2, 3]))
    d = {'comp_a' : {'a1' : 3, 'a2' : 4.5}, 'comp_b' : {'b1' : 'b', 'b2' : [1, 2, 3]}}
    _test_dict_round_trip(obj, d)

def test_composition_flattened() -> None:
    """Tests behavior of flattened components."""
    obj = FlattenedComposedAB(FlattenedComponentA(3, 4.5), FlattenedComponentB('b', [1, 2, 3]))
    d = {'a1' : 3, 'a2' : 4.5, 'b1' : 'b', 'b2' : [1, 2, 3]}
    _test_dict_round_trip(obj, d)

def test_list_field() -> None:
    """Tests a list field."""
    # basic data type
    @dataclass
    class DCList(DictDataclass):
        xs: list[int]
    for xs in [[], [0], [0, 1]]:
        obj = DCList(xs)
        d = {'xs': xs}
        _test_dict_round_trip(obj, d)
    # incorrect value types
    with pytest.raises(TypeError, match="'int' object is not iterable"):
        _ = DCList.from_dict({'xs': 0})
    # NOTE: wrong collection type is coerced
    assert DCList.from_dict({'xs': ()}) == DCList([])
    assert DCList.from_dict({'xs': (0, 1)}) == DCList([0, 1])
    with pytest.raises(
        FieldTypeValidationError,
        match=r"field 'xs' .* value .* does not match expected type list\[int\]",
    ):
        _ = DCList.from_dict({'xs': [0, 'a']})
    # nested DictDataclass
    obj = NestedList([NestedComponentA(1, 2.0), NestedComponentA(3, 4.0)])
    d = {'comps': [{'a1': 1, 'a2': 2.0}, {'a1': 3, 'a2': 4.0}]}
    _test_dict_round_trip(obj, d)

def test_dict_field() -> None:
    """Tests a dict field."""
    # basic data type
    @dataclass
    class DCDict(DictDataclass):
        mapping: dict[str, int]
    for mapping in [{}, {'a': 1}, {'a': 1, 'b': 2}]:
        obj = DCDict(mapping)
        d = {'mapping': mapping}
        _test_dict_round_trip(obj, d)
    # incorrect value types
    with pytest.raises(AttributeError, match="'int' object has no attribute 'items'"):
        _ = DCDict.from_dict({'mapping': 0})
    with pytest.raises(AttributeError, match="'list' object has no attribute 'items'"):
        _ = DCDict.from_dict({'mapping': [0, 1]})
    with pytest.raises(
        FieldTypeValidationError,
        match=r"field 'mapping' .* value .* does not match expected type dict\[str, int\]",
    ):
        _ = DCDict.from_dict({'mapping': {1: 'a'}})
    # nested DictDataclass
    obj = NestedDict({'a': NestedComponentA(1, 2.0), 'b': NestedComponentA(3, 4.0)})
    d = {'comps': {'a': {'a1': 1, 'a2': 2.0}, 'b': {'a1': 3, 'a2': 4.0}}}
    _test_dict_round_trip(obj, d)

def test_tuple_field() -> None:
    """Tests a tuple field."""
    # empty tuple
    @dataclass
    class DCTup0(DictDataclass):
        tup: tuple[()]
    obj = DCTup0(())
    d = {'tup': ()}
    _test_dict_round_trip(obj, d)
    # incorrect value types
    with pytest.raises(ValueError, match='expected tuple length 0, got 1'):
        _ = DCTup0.from_dict({'tup': (0,)})
    assert DCTup0.from_dict({'tup': []}) == DCTup0(())
    # length-1 tuple
    @dataclass
    class DCTup1(DictDataclass):
        tup: tuple[int]
    obj = DCTup1((1,))
    d = {'tup': (1,)}
    _test_dict_round_trip(obj, d)
    # incorrect value types
    for tup in [(), (0, 1)]:
        with pytest.raises(ValueError, match=f'expected tuple length 1, got {len(tup)}'):
            _ = DCTup1.from_dict({'tup': tup})
    with pytest.raises(
        FieldTypeValidationError,
        match=r"field 'tup' of .* value .* does not match expected type tuple\[int\]",
    ):
        _ = DCTup1.from_dict({'tup': ('a',)})
    assert DCTup1.from_dict({'tup': [1]}) == DCTup1((1,))
    # length-2 heterogeneous tuple
    @dataclass
    class DCTup2(DictDataclass):
        tup: tuple[int, str]
    obj = DCTup2((1, 'a'))
    d = {'tup': (1, 'a')}
    _test_dict_round_trip(obj, d)
    # incorrect value types
    for tup in [(), (0,), (0, 'a', 2)]:
        with pytest.raises(ValueError, match=f'expected tuple length 2, got {len(tup)}'):
            _ = DCTup2.from_dict({'tup': tup})
    for tup in [(1, 2), ('a', 'b'), (1.0, 'a')]:
        with pytest.raises(
            FieldTypeValidationError,
            match=r"field 'tup' of .* value .* does not match expected type tuple\[int, str\]",
        ):
            _ = DCTup2.from_dict({'tup': tup})
    assert DCTup2.from_dict({'tup': [1, 'a']}) == DCTup2((1, 'a'))
    # homogeneous tuple of variable length
    @dataclass
    class DCTupVar(DictDataclass):
        tup: tuple[int, ...]
    for n in [0, 1, 5]:
        tup = tuple(range(n))
        obj = DCTupVar(tuple(range(n)))
        d = {'tup': tup}
        _test_dict_round_trip(obj, d)
    # incorrect value types
    for tup in [(1.0,), ('a',), (1, 2.0), (1, 'a')]:
        with pytest.raises(
            FieldTypeValidationError,
            match=r"field 'tup' of .* value .* does not match expected type tuple\[int, \.\.\.\]",
        ):
            _ = DCTupVar.from_dict({'tup': tup})
    for tup in [(), (0, 1, 2)]:
        assert DCTupVar.from_dict({'tup': list(tup)}) == DCTupVar(tup)
    # invalid tuple var syntax (type-checking error occurs in __init__)
    @dataclass
    class DCTupEllipsis(DictDataclass):
        tup: tuple[...]  # type: ignore[misc]
    for tup in [(), (0,), ('a',), (0, 1), (0, 'a')]:
        with pytest.raises(
            FieldTypeValidationError,
            match=r"field 'tup' of .* value .* does not match expected type tuple\[\.\.\.\]",
        ):
            _ = DCTupEllipsis(tup)  # type: ignore[arg-type]

class TestIterableABC:
    """Tests DictDataclasses with an Iterable/Sequence/Collection ABC field."""

    @pytest.mark.parametrize('cls', [DCIterable, DCSequence, DCCollection])
    @pytest.mark.parametrize('xs', [(), [], (0,), [0], (0, 1), [0, 1]])
    def test_sequence_value(self, cls: type, xs: Sequence[int]) -> None:
        """Tests converting sequence values of the correct type."""
        obj = cls(xs)
        d = {'xs': xs}
        _test_dict_round_trip(obj, d)

    @pytest.mark.parametrize('cls', [DCIterable, DCSequence, DCCollection])
    def test_range_value(self, cls: type[DictDataclass]) -> None:
        """Tests converting a range value."""
        xs = range(5)
        obj = cls(xs)  # type: ignore[call-arg]
        d = {'xs': xs}
        assert obj.to_dict() == d
        with pytest.raises(TypeError, match="'map' object cannot be interpreted as an integer"):
            _ = cls.from_dict(d)

    @pytest.mark.parametrize('cls', [DCIterable, DCSequence, DCCollection])
    @pytest.mark.parametrize('xs', [{}, {0: 'a'}])
    def test_dict_value(self, cls: type[DictDataclass], xs: dict[int, Any]) -> None:
        """Tests converting a dict value."""
        d = {'xs': xs}
        if cls is DCSequence:
            with raises_field_type_err(cls, 'xs', Sequence, xs):
                _ = cls(xs)  # type: ignore[arg-type]
            obj = None
        else:
            obj = cls(xs)  # type: ignore[call-arg]
        if xs:
            with pytest.raises(
                TypeError,
                match='[Cc]annot convert dictionary update sequence element #0 to a sequence',
            ):
                _ = cls.from_dict(d)
        else:
            if cls is DCSequence:
                with raises_field_type_err(cls, 'xs', Sequence, xs):
                    _ = cls.from_dict(d)
            else:
                assert obj is not None
                _test_dict_round_trip(obj, d)

    @pytest.mark.parametrize('cls', [DCIterable, DCSequence, DCCollection])
    @pytest.mark.parametrize('xs', [set(), {0}, {0, 1}])
    def test_set_value(self, cls: type[DictDataclass], xs: set[int]) -> None:
        """Tests converting a set value."""
        d = {'xs': xs}
        if cls is DCSequence:
            with raises_field_type_err(cls, 'xs', Sequence, xs):
                _ = cls(xs)  # type: ignore[arg-type]
            with raises_field_type_err(cls, 'xs', Sequence, xs):
                _ = cls.from_dict(d)
        else:
            obj = cls(xs)  # type: ignore[call-arg]
            _test_dict_round_trip(obj, d)

    @pytest.mark.parametrize('cls', [DCIterable, DCSequence, DCCollection])
    @pytest.mark.parametrize('xs', [('a',), ['a'], (1, 'a'), [1, 'a']])
    def test_sequence_with_invalid_elements(self, cls: type[DictDataclass], xs: Sequence[Any]) -> None:
        """Tests converting a sequence with elements of the incorrect type."""
        d = {'xs': xs}
        if cls is DCSequence:
            with raises_field_type_err(cls, 'xs', Sequence, xs):
                _ = cls(xs)
            with raises_field_type_err(cls, 'xs', Sequence, xs):
                _ = cls.from_dict(d)
        else:
            obj = cls(xs)  # type: ignore[call-arg]
            _test_dict_round_trip(obj, d)


@pytest.mark.parametrize('annotations', [False, True])
@pytest.mark.parametrize('a', [3, 3.7, '3', '3.7'])
@pytest.mark.parametrize('b', ['b', 4])
def test_make_dataclass(annotations: bool, a: Any, b: Any) -> None:
    """Tests behavior of make_dataclass."""
    if annotations:
        fields = [('a', int), ('b', str)]
    else:
        fields = ['a', 'b']
    dc = make_dataclass('TestDataclass', fields, bases=(DictDataclass,))
    assert issubclass(dc, DictDataclass)
    d = {'a': a, 'b': b}
    # DictDataclass validates by default
    if annotations and (not (isinstance(a, int) and isinstance(b, str))):
        with pytest.raises(FieldTypeValidationError, match='does not match expected type'):
            _ = dc.from_dict(d)
    else:
        obj = dc.from_dict(d)
        assert type(obj) is dc
        _test_dict_round_trip(obj, d)

def test_wrap_dataclass() -> None:
    """Tests behavior of wrap_dataclass."""
    class WrappedDataclass(DataclassMixin):
        pass
    WrappedCompA = WrappedDataclass.wrap_dataclass(NestedComponentA)
    assert issubclass(WrappedCompA, NestedComponentA)
    assert issubclass(WrappedCompA, WrappedDataclass)
    obj = WrappedCompA(3, 4.7)
    _test_dict_round_trip(obj, {'a1': 3, 'a2': 4.7})

def test_type_field() -> None:
    """Tests behavior of the 'type' field in a DictDataclass's output dict."""
    @dataclass
    class DC1(DictDataclass):
        type: int
    _test_dict_round_trip(DC1(1), {'type': 1})
    @dataclass
    class DC2(DictDataclass, store_type='name'):
        x: int
    _test_dict_round_trip(DC2(1), {'type': 'DC2', 'x': 1})
    @dataclass
    class DC3(DictDataclass, store_type='qualname'):
        x: int
    obj = DC3(1)
    d = obj.to_dict()
    assert d == {'type': 'tests.test_dict.test_type_field.<locals>.DC3', 'x': 1}
    _test_dict_round_trip(obj, d)
    assert DC3.from_dict({'type': 'DC3', 'x': 1}) == obj
    with pytest.raises(ValueError, match='fake is not a known subclass of DC3'):
        _ = DC3.from_dict({'type': 'fake', 'x': 1})
    # 'type' dataclass field prohibited (this is caught at dataclass wrap time)
    with pytest.raises(TypeError, match="'type' is a reserved dict field"):
        @dataclass
        class DC4(DictDataclass, store_type='name'):
            type: int
    with pytest.raises(TypeError, match="'type' is a reserved dict field"):
        @dataclass
        class DC5(DictDataclass, store_type='name'):
            type: Optional[int] = None
    # string-annotated dataclass fields
    @dataclass
    class DC6(DictDataclass):
        x: 'int'
        y: 'numbers.Number'  # type: ignore[name-defined]  # noqa: F821
    obj = DC6(1, 2)
    _test_dict_round_trip(obj)
    # globally-scoped class, as string
    @dataclass
    class DC7(DictDataclass):
        a: 'NestedComponentA'
    obj = DC7(NestedComponentA(1, 3.7))
    d = obj.to_dict()
    assert 'NestedComponentA' in globals()
    # NOTE: type is in global scope, so it can be resolved from string annotation
    _test_dict_round_trip(obj)
    # fully qualified name OK
    @dataclass
    class DC8(DictDataclass):
        a: 'tests.test_dict.NestedComponentA'  # type: ignore[name-defined]  # noqa: F821
    obj = DC8(NestedComponentA(1, 3.7))
    _test_dict_round_trip(obj)
    # locally-scoped class, as string (no way to fully qualify it)
    @dataclass
    class DC9(DictDataclass):
        x: 'DC1'
    obj = DC9(DC1(1))
    _test_dict_round_trip(obj)
    # Annotated, as a string
    @dataclass
    class DC10(DictDataclass):
        x: 'Annotated[int, Doc("an int")]'
    obj = DC10(1)
    _test_dict_round_trip(obj)

def test_flatten_class_setting() -> None:
    """Tests the flatten=True class setting for DictDataclass."""
    @dataclass
    class DC(DictDataclass):
        y3: int
    @dataclass
    class DCNested(DictDataclass):
        x2: DC
        y2: int
    @dataclass
    class DCFlat(DictDataclass, flatten=True):
        x2: DC
        y2: int
    # no flattening
    @dataclass
    class DCNestedInNested(DictDataclass):
        x1: DCNested
        y1: int
    obj = DCNestedInNested(DCNested(DC(3), 2), 1)
    _test_dict_round_trip(obj, {'x1': {'x2': {'y3': 3}, 'y2': 2}, 'y1': 1})
    # only the outer level is flattened
    @dataclass
    class DCNestedInFlat(DictDataclass, flatten=True):
        x1: DCNested
        y1: int
    obj = DCNestedInFlat(DCNested(DC(3), 2), 1)
    _test_dict_round_trip(obj, {'x2': {'y3': 3}, 'y2': 2, 'y1': 1})
    # only the inner level is flattened
    @dataclass
    class DCFlatInNested(DictDataclass):
        x1: DCFlat
        y1: int
    obj = DCFlatInNested(DCFlat(DC(3), 2), 1)
    _test_dict_round_trip(obj, {'x1': {'y3': 3, 'y2': 2}, 'y1': 1})
    # inner and outer levels are flattened
    @dataclass
    class DCFlatInFlat(DictDataclass, flatten=True):
        x1: DCFlat
        y1: int
    obj = DCFlatInFlat(DCFlat(DC(3), 2), 1)
    _test_dict_round_trip(obj, {'y3': 3, 'y2': 2, 'y1': 1})
    # attempt to flatten when both inner and outer have the same field
    @dataclass
    class DCInner(DictDataclass):
        a: int
        b: int
    @dataclass
    class DCOuter(DictDataclass, flatten=True):
        inner: DCInner
        a: int
    obj = DCOuter(DCInner(1, 2), 3)
    with pytest.raises(ValueError, match="duplicate field name or alias 'a'"):
        _ = obj.to_dict()

def test_flatten_field_setting() -> None:
    """Tests the flatten=True field setting for DictDataclass."""
    @dataclass
    class A:
        x: int
    @dataclass
    class B(DictDataclass):
        x: int
    @dataclass
    class DC1(DictDataclass):
        # x has a basic type, so flattening has no effect
        x: int = field(metadata={'flatten': True})
    _test_dict_round_trip(DC1(1), {'x': 1})
    @dataclass
    class DC2(DictDataclass):
        # A is *not* a DictDataclass, so flattening has no effect
        a: A = field(metadata={'flatten': True})
    _test_dict_round_trip(DC2(A(1)), {'a': A(1)})
    @dataclass
    class DC3(DictDataclass):
        b: B = field(metadata={'flatten': True})
    _test_dict_round_trip(DC3(B(1)), {'x': 1})
    @dataclass
    class DC4(DictDataclass, flatten=True):
        b: B
    _test_dict_round_trip(DC4(B(1)), {'x': 1})
    # field setting supersedes class setting
    @dataclass
    class DC5(DictDataclass, flatten=True):
        b: B = field(metadata={'flatten': False})
    _test_dict_round_trip(DC5(B(1)), {'b': {'x': 1}})

def test_allow_extra_fields() -> None:
    """Tests behavior of allow_extra_fields=False for DictDataclass."""
    @dataclass
    class InnerLax(DictDataclass):
        x: int = 1
    @dataclass
    class InnerStrict(DictDataclass, allow_extra_fields=False):
        x: int = 1
    for cls in [InnerLax, InnerStrict]:
        assert cls.from_dict({}) == cls()
        assert cls.from_dict({'x': 2}) == cls(x=2)
    assert InnerLax.from_dict({'x': 1, 'y': 2}) == InnerLax()
    with pytest.raises(ValueError, match=re.escape("unknown dict fields for InnerStrict: ['y']")):
        _ = InnerStrict.from_dict({'x': 1, 'y': 2})
    @dataclass
    class OuterLaxInnerLax(DictDataclass):
        z: InnerLax
    @dataclass
    class OuterLaxInnerStrict(DictDataclass):
        z: InnerStrict
    @dataclass
    class OuterStrictInnerLax(DictDataclass, allow_extra_fields=False):
        z: InnerLax
    @dataclass
    class OuterStrictInnerStrict(DictDataclass, allow_extra_fields=False):
        z: InnerStrict
    for cls in [OuterLaxInnerLax, OuterLaxInnerStrict, OuterStrictInnerLax, OuterStrictInnerStrict]:
        inner_cls = cls.__dataclass_fields__['z'].type  # type: ignore[attr-defined]
        assert cls.from_dict({'z': {'x': 1}}) == cls(inner_cls())  # type: ignore[attr-defined]
    for cls in [OuterLaxInnerLax, OuterStrictInnerLax]:
        inner_cls = cls.__dataclass_fields__['z'].type  # type: ignore[attr-defined]
        assert cls.from_dict({'z': {'y': 1}}) == cls(inner_cls())
    for cls in [OuterLaxInnerStrict, OuterStrictInnerStrict]:
        inner_cls = cls.__dataclass_fields__['z'].type  # type: ignore[attr-defined]
        for d in [{'y': 1}, {'x': 1, 'y': 1}]:
            with pytest.raises(ValueError, match=re.escape(f"unknown dict fields for {inner_cls.__name__}: ['y']")):
                _ = cls.from_dict({'z': d})
    for cls in [OuterStrictInnerLax, OuterStrictInnerStrict]:
        with pytest.raises(ValueError, match=re.escape(f"unknown dict fields for {cls.__name__}: ['extra']")):
            _ = cls.from_dict({'z': {'x': 1}, 'extra': None})  # type: ignore[attr-defined]

def test_store_type_setting() -> None:
    """Tests behavior of the store_type setting."""
    # invalid mode
    with raises_field_type_err(DictDataclassSettings, 'store_type', StoreTypeMode, 'fake'):
        @dataclass
        class DCFake(DictDataclass, store_type='fake'):
            ...
    # default store_type mode is 'off'
    @dataclass
    class DC1(DictDataclass):
        ...
    settings1 = DC1._dict_dataclass_settings()
    assert settings1.store_type == 'off'
    assert settings1.should_store_type() is False
    @dataclass
    class DC2(DC1):
        ...
    settings2 = DC2._dict_dataclass_settings()
    assert settings2.store_type == 'off'
    @dataclass
    class DC3(DC1, store_type='name'):
        ...
    settings3 = DC3._dict_dataclass_settings()
    assert settings3.store_type == 'name'
    assert settings3.should_store_type() is True
    @dataclass
    class DC4(DC3):
        ...
    settings4 = DC4._dict_dataclass_settings()
    assert settings4.store_type == 'name'
    @dataclass
    class DC5(DC3, store_type='off'):
        ...
    settings5 = DC5._dict_dataclass_settings()
    assert settings5.store_type == 'off'
    # other base class won't interfere
    class OtherClass:
        pass
    @dataclass
    class DC6(OtherClass, DC3):
        ...
    settings6 = DC6._dict_dataclass_settings()
    assert settings6.store_type == 'name'
    # multiple inheritance with conflicting settings (uses MRO)
    @dataclass
    class DC7(DictDataclass, store_type='qualname'):
        ...
    @dataclass
    class DC8(DC3, DC7):
        ...
    settings8 = DC8._dict_dataclass_settings()
    assert settings8.store_type == 'name'
    @dataclass
    class DC9(DC7, DC3):
        ...
    settings9 = DC9._dict_dataclass_settings()
    assert settings9.store_type == 'qualname'
    # DC7 takes priority since it comes first
    @dataclass
    class DC10(DC7, DC1):
        ...
    settings10 = DC10._dict_dataclass_settings()
    assert settings10.store_type == 'qualname'
    # DC7 had an explicit kwarg set, but DC1 still takes priority since it comes first
    @dataclass
    class DC11(DC1, DC7):
        ...
    settings11 = DC11._dict_dataclass_settings()
    assert settings11.store_type == 'off'
    # DC2's kwarg takes priority over DC7's since it appears first
    @dataclass
    class DC12(DC3, DC7):
        ...
    settings12 = DC12._dict_dataclass_settings()
    assert settings12.store_type == 'name'

def test_store_type_with_flatten() -> None:
    """Tests behavior of the store_type setting when combined with flatten=True."""
    @dataclass
    class DC1(DictDataclass, store_type='name'):
        a: int
    @dataclass
    class DC2(DictDataclass, store_type='name'):
        dc1: DC1
        b: int
    assert DC2(DC1(1), 2).to_dict() == {'type': 'DC2', 'dc1': {'type': 'DC1', 'a': 1}, 'b': 2}
    @dataclass
    class DC2(DictDataclass, store_type='name', flatten=True):
        dc1: DC1
        b: int
    with pytest.raises(ValueError, match="flattened field 'dc1' may not store a 'type' field in dict"):
        _ = DC2(DC1(1), 2).to_dict()
    @dataclass
    class Inner1(DictDataclass, store_type='off'):
        x: int
    @dataclass
    class Inner2(DictDataclass, store_type='name'):
        x: int
    @dataclass
    class Outer11(DictDataclass, store_type='off'):
        inner: Inner1 = field(metadata={'flatten': True})
    _test_dict_round_trip(Outer11(Inner1(1)), {'x': 1})
    @dataclass
    class Outer12(DictDataclass, store_type='off'):
        inner: Inner2 = field(metadata={'flatten': True})
    obj = Outer12(Inner2(1))
    with pytest.raises(ValueError, match="flattened field 'inner' may not store a 'type' field in dict"):
        _ = obj.to_dict()
    with pytest.raises(ValueError, match='Inner2 is not a known subclass of Outer12'):
        _ = Outer12.from_dict({'type': 'Inner2', 'x': 1})
    @dataclass
    class Outer21(DictDataclass, store_type='name'):
        inner: Inner1 = field(metadata={'flatten': True})
    _test_dict_round_trip(Outer21(Inner1(1)), {'type': 'Outer21', 'x': 1})
    @dataclass
    class Outer22(DictDataclass, store_type='name'):
        inner: Inner2 = field(metadata={'flatten': True})
    obj = Outer22(Inner2(1))
    with pytest.raises(ValueError, match="flattened field 'inner' may not store a 'type' field in dict"):
        _ = obj.to_dict()
    with pytest.raises(ValueError, match='Inner2 is not a known subclass of Outer22'):
        _ = Outer22.from_dict({'type': 'Inner2', 'x': 1})

def test_suppress_field() -> None:
    """Tests behavior of setting the 'suppress' option on a field."""
    obj = DCSuppress()
    d = {'x': 1, 'z': 3}
    assert obj.to_dict() == d
    assert obj.to_dict(full=True) == d
    assert DCSuppress.from_dict(d) == obj
    obj = DCSuppress(y=100)
    assert obj.to_dict() == d
    assert obj.to_dict(full=True) == d
    assert DCSuppress.from_dict(d).y == 2
    d2 = {'z': 3}
    obj2 = DCSuppress2()
    assert obj2.to_dict() == d2
    assert obj2.to_dict(full=True) == d
    assert DCSuppress2.from_dict(d2) == obj2
    assert DCSuppress2.from_dict(d) == obj2
    obj2 = DCSuppress2(y=100)
    assert obj2.to_dict() == {'z': 3}
    assert obj2.to_dict(full=True) == d
    assert DCSuppress2.from_dict(d).y == 2

def test_suppress_required_field() -> None:
    """Tests that a required field with suppress=True cannot create a valid dict."""
    @dataclass
    class DCSuppressRequired(DictDataclass):
        x: int = field(metadata={'suppress': True})
    with pytest.raises(TypeError, match='missing 1 required positional argument'):
        _ = DCSuppressRequired()  # type: ignore[call-arg]
    obj = DCSuppressRequired(1)
    assert obj.to_dict() == {}
    with pytest.raises(MissingRequiredFieldError, match="'x' field is required"):
        _ = DCSuppressRequired.from_dict({})
    _ = DCSuppressRequired.from_dict({'x': 1})

def test_suppress_defaults() -> None:
    """Tests behavior of the suppress_defaults option, both at the class level and the field level."""
    @dataclass
    class DC(DictDataclass):
        x: int = 1
    settings = DC._dict_dataclass_settings()
    assert settings.suppress_defaults is True
    obj = DC()
    assert obj.to_dict() == {}
    assert obj.to_dict(full=True) == {'x': 1}
    obj = DC(2)
    assert obj.to_dict() == {'x': 2}
    assert obj.to_dict(full=True) == {'x': 2}
    @dataclass
    class DC(DictDataclass, suppress_defaults=False):
        x: int = 1
    obj = DC()
    assert obj.to_dict() == {'x': 1}
    assert obj.to_dict(full=True) == {'x': 1}
    @dataclass
    class DC(DictDataclass):
        x: int = field(default=1, metadata={'suppress_default': False})
    obj = DC()
    assert obj.to_dict() == {'x': 1}
    assert obj.to_dict(full=True) == {'x': 1}
    @dataclass
    class DC(DictDataclass, suppress_defaults=False):
        x: int = field(default=1, metadata={'suppress_default': True})
    obj = DC()
    assert obj.to_dict() == {}
    assert obj.to_dict(full=True) == {'x': 1}

def test_suppress_none() -> None:
    """Tests behavior of the suppress_none option, both at the class level and the field level."""
    # class-level suppress_none
    @dataclass
    class DC(DictDataclass, suppress_none=True):
        x: Optional[int] = 1
    obj = DC(None)
    assert obj.to_dict() == {}
    assert obj.to_dict(full=True) == {'x': None}
    assert DC.from_dict({}) == DC(1)
    assert DC.from_dict({'x': None}) == obj
    # field-level suppress_none
    @dataclass
    class DC(DictDataclass):
        x: Optional[int] = 1
        y: Optional[int] = field(default=2, metadata={'suppress_none': True})
    obj = DC(None, None)  # type: ignore[call-arg]
    assert obj.to_dict() == {'x': None}
    assert obj.to_dict(full=True) == {'x': None, 'y': None}
    assert DC.from_dict({}) == DC(1, 2)  # type: ignore[call-arg]
    # field-level overrides class level
    @dataclass
    class DC(DictDataclass, suppress_none=True):
        x: Optional[int] = field(default=1, metadata={'suppress_none': False})
    assert DC(None).to_dict() == {'x': None}
    # suppress overrides suppress_none at class level
    @dataclass
    class DC(DictDataclass, suppress_none=True):
        x: Optional[int] = field(default=1, metadata={'suppress': False})
    assert DC(None).to_dict() == {'x': None}
    # suppress overrides suppress_none at field level
    @dataclass
    class DC(DictDataclass):
        x: Optional[int] = field(default=1, metadata={'suppress_none': True, 'suppress': False})
    assert DC(None).to_dict() == {'x': None}
    @dataclass
    class DC(DictDataclass):
        x: Optional[int] = field(default=1, metadata={'suppress_none': False, 'suppress': True})
    assert DC(None).to_dict() == {}
    # non-default field is fine
    @dataclass
    class DC(DictDataclass, suppress_none=True):
        x: Optional[int]
    assert DC(None).to_dict() == {}
    assert DC(1).to_dict() == {'x': 1}
    with pytest.raises(MissingRequiredFieldError, match="'x' field is required"):
        _ = DC.from_dict({})
    # suppress_none is based on the value, not the type
    @dataclass
    class DC(DictDataclass, validate=False, suppress_none=True):
        x: int
    assert DC(None).to_dict() == {}  # pyrefly: ignore[bad-argument-type]

def test_to_dict_full_nested() -> None:
    """Tests that full=True applies recursively to nested DictDataclass."""
    @dataclass
    class Inner(DictDataclass):
        x: int = 1
    @dataclass
    class Outer(DictDataclass):
        inner: Inner = field(default_factory=Inner)
    obj = Outer()
    assert obj.to_dict() == {}
    assert obj.to_dict(full=True) == {'inner': {'x': 1}}

def test_class_var() -> None:
    """Tests the behavior of ClassVars."""
    @dataclass
    class DC1(DictDataclass):
        x: ClassVar[int]
    obj = DC1()
    assert obj.to_dict() == {}
    assert obj.to_dict(full=True) == {}
    assert DC1.from_dict({}) == obj
    with pytest.raises(AttributeError, match='object has no attribute'):
        _ = obj.x
    @dataclass
    class DC2(DictDataclass):
        x: ClassVar[int] = field(metadata={'suppress': False})
    obj = DC2()
    with pytest.raises(AttributeError, match='object has no attribute'):
        _ = obj.to_dict()
    assert DC2.from_dict({}) == obj
    @dataclass
    class DC3(DictDataclass):
        x: ClassVar[int] = 1
    obj = DC3()
    assert obj.to_dict() == {}
    assert obj.to_dict(full=True) == {}
    obj0 = DC3.from_dict({})
    assert obj0 == obj
    assert obj0.x == 1
    # ClassVar gets ignored when loading from dict
    obj1 = DC3.from_dict({'x': 1})
    assert obj1 == obj
    assert obj1.x == 1
    obj2 = DC3.from_dict({'x': 2})
    assert obj2 == obj
    assert obj2.x == 1
    DC3.x = 2
    obj = DC3()
    assert obj.to_dict() == {}
    # ClassVar field has to override with suppress=False to include it
    assert obj.to_dict(full=True) == {}
    @dataclass
    class DC4(DictDataclass):
        x: ClassVar[int] = field(default=1, metadata={'suppress': False})
    obj = DC4()
    assert obj.to_dict() == {'x': 1}  # equals default, but suppress=False overrides it
    assert obj.to_dict(full=True) == {'x': 1}
    obj0 = DC4.from_dict({})
    assert obj0 == obj
    obj2 = DC4.from_dict({'x': 2})
    assert obj2 == obj
    assert obj2.x == 1
    DC4.x = 2
    obj = DC4()
    assert obj.to_dict() == {'x': 2}  # no longer equals default
    assert obj.to_dict(full=True) == {'x': 2}

def test_alias() -> None:
    """Tests the 'alias' field setting for DictDataclass."""
    with pytest.raises(TypeError, match="duplicate field name or alias 'y'"):
        @dataclass
        class DC1(DictDataclass):
            x: int = field(metadata={'alias': 'y'})
            y: int
    with pytest.raises(TypeError, match="duplicate field name or alias 'y'"):
        @dataclass
        class DC2(DictDataclass):
            y: int
            x: int = field(metadata={'alias': 'y'})
    with pytest.raises(TypeError, match="duplicate field name or alias 'y'"):
        @dataclass
        class DC3(DictDataclass):
            x1: int = field(metadata={'alias': 'y'})
            x2: int = field(metadata={'alias': 'y'})
    @dataclass
    class DC4(DictDataclass):
        x: int = field(metadata={'alias': 'y'})
    obj = DC4(4)
    assert obj == DC4(x=4)
    assert obj.to_dict() == {'y': 4}
    assert DC4.from_dict(obj.to_dict()) == obj
    with pytest.raises(ValueError, match=re.escape("'x' field (alias 'y') is required")):
        _ = DC4.from_dict({'x': 4})
    assert DC4.from_dict({'x': 3, 'y': 4}) == obj

def test_to_dict_alias() -> None:
    """Tests the 'to_dict_alias' field setting for DictDataclass."""
    with pytest.raises(TypeError, match="duplicate field name or alias 'y'"):
        @dataclass
        class DC(DictDataclass):
            x: int = field(metadata={'to_dict_alias': 'y'})
            y: int
    with pytest.raises(TypeError, match="duplicate field name or alias 'y'"):
        @dataclass
        class DC(DictDataclass):
            x1: int = field(metadata={'to_dict_alias': 'y'})
            x2: int = field(metadata={'alias': 'y'})
    # to_dict_alias overrides field name
    @dataclass
    class DC1(DictDataclass):
        x: int = field(metadata={'to_dict_alias': 'y'})
    settings = DC1._dict_dataclass_field_settings('x')
    assert settings._all_aliases == ['y']
    assert settings._to_dict_alias == 'y'
    assert settings._all_aliases_for_name('x') == ['x', 'y']
    obj = DC1(x=1)
    assert obj.to_dict() == {'y': 1}
    with pytest.raises(MissingRequiredFieldError, match="'x' field is required"):
        _ = DC1.from_dict({'y': 1})
    assert DC1.from_dict({'x': 1}) == DC1(x=1)
    # to_dict_alias overrides alias
    @dataclass
    class DC2(DictDataclass):
        x: int = field(metadata={'alias': 'y', 'to_dict_alias': 'z'})
    settings = DC2._dict_dataclass_field_settings('x')
    assert settings._all_aliases == ['z', 'y']
    assert settings._to_dict_alias == 'z'
    assert settings._all_aliases_for_name('x') == ['z', 'y']
    obj = DC2(x=2)
    assert obj.to_dict() == {'z': 2}
    for d in [{'z': 2}, {'x': 2}]:
        with pytest.raises(MissingRequiredFieldError, match=re.escape("'x' field (alias 'y') is required")):
            _ = DC2.from_dict(d)
    assert DC2.from_dict({'y': 2}) == DC2(2)
    # collision in nested field
    @dataclass
    class DCOuter1(DictDataclass, flatten=True):
        y: int
        dc1: DC1
    obj = DCOuter1(y=1, dc1=DC1(x=1))
    with pytest.raises(ValueError, match="duplicate field name or alias 'y'"):
        _ = obj.to_dict()
    @dataclass
    class DCOuter2(DictDataclass, flatten=True):
        dc1_a: DC1
        dc1_b: DC1
    obj = DCOuter2(dc1_a=DC1(x=1), dc1_b=DC1(x=1))
    with pytest.raises(ValueError, match="duplicate field name or alias 'y'"):
        _ = obj.to_dict()

def test_from_dict_alias() -> None:
    """Tests the 'from_dict_alias' field setting for DictDataclass."""
    with pytest.raises(TypeError, match="duplicate field name or alias 'y'"):
        @dataclass
        class DC(DictDataclass):
            x: int = field(metadata={'from_dict_alias': 'y'})
            y: int
    with pytest.raises(TypeError, match="duplicate field name or alias 'y'"):
        @dataclass
        class DC(DictDataclass):
            x1: int = field(metadata={'from_dict_alias': 'y'})
            x2: int = field(metadata={'alias': 'y'})
    # from_dict_alias overrides field name
    @dataclass
    class DC1(DictDataclass):
        x: int = field(metadata={'from_dict_alias': 'y'})
    settings = DC1._dict_dataclass_field_settings('x')
    assert settings._all_aliases == ['y']
    assert settings._from_dict_aliases == ['y']
    assert settings._all_aliases_for_name('x') == ['x', 'y']
    obj = DC1(x=1)
    assert obj.to_dict() == {'x': 1}
    with pytest.raises(MissingRequiredFieldError, match=re.escape("'x' field (alias 'y') is required")):
        _ = DC1.from_dict({'x': 1})
    assert DC1.from_dict({'y': 1}) == DC1(x=1)
    # from_dict_alias overrides alias
    @dataclass
    class DC2(DictDataclass):
        x: int = field(metadata={'alias': 'y', 'from_dict_alias': 'z'})
    settings = DC2._dict_dataclass_field_settings('x')
    assert settings._all_aliases == ['y', 'z']
    assert settings._from_dict_aliases == ['z']
    assert settings._all_aliases_for_name('x') == ['y', 'z']
    obj = DC2(x=2)
    assert obj.to_dict() == {'y': 2}
    for key in ['x', 'y']:
        with pytest.raises(MissingRequiredFieldError, match=re.escape("'x' field (alias 'z') is required")):
            _ = DC2.from_dict({key: 2})
    assert DC2.from_dict({'z': 2}) == DC2(x=2)
    # from_dict_alias list
    @dataclass
    class DC3(DictDataclass):
        x: int = field(metadata={'from_dict_alias': ['y', 'z']})
    settings = DC3._dict_dataclass_field_settings('x')
    assert settings._all_aliases == ['y', 'z']
    assert settings._from_dict_aliases == ['y', 'z']
    assert settings._all_aliases_for_name('x') == ['x', 'y', 'z']
    obj = DC3(x=3)
    assert obj.to_dict() == {'x': 3}
    with pytest.raises(MissingRequiredFieldError, match=re.escape("'x' field (alias 'y') is required")):
        _ = DC3.from_dict({'x': 3})
    for key in ['y', 'z']:
        assert DC3.from_dict({key: 3}) == DC3(x=3)
    assert DC3.from_dict({'y': 2, 'z': 3}) == DC3(x=2)
    assert DC3.from_dict({'x': 1, 'z': 3}) == DC3(x=3)
    assert DC3.from_dict({'x': 1, 'y': 2, 'z': 3}) == DC3(x=2)
    # length-0 from_dict_alias list, required field
    @dataclass
    class DC4(DictDataclass):
        x: int = field(metadata={'from_dict_alias': []})
    settings = DC4._dict_dataclass_field_settings('x')
    assert settings._all_aliases == []
    assert settings._from_dict_aliases == []
    assert settings._all_aliases_for_name('x') == ['x']
    obj = DC4(x=4)
    assert obj.to_dict() == {'x': 4}
    with pytest.raises(MissingRequiredFieldError, match=re.escape("'x' field is required")):
        _ = DC4.from_dict({'x': 4})
    # length-0 from_dict_alias list, optional field
    @dataclass
    class DC5(DictDataclass):
        x: int = field(default=5, metadata={'from_dict_alias': []})
    assert DC5.from_dict({'x': 100}) == DC5(x=5)
    # collision in nested field
    @dataclass
    class DCOuter1(DictDataclass, flatten=True):
        y: int
        dc1: DC1
    obj = DCOuter1(y=1, dc1=DC1(x=1))
    assert obj.to_dict() == {'y': 1, 'x': 1}
    for d in [{'y': 1}, {'y': 1, 'x': 1}]:
        with pytest.raises(TypeError, match="duplicate field name or alias 'y'"):
            _ = DCOuter1.from_dict(d)
    @dataclass
    class DCOuter2(DictDataclass, flatten=True):
        dc1_a: DC1
        dc1_b: DC1
    obj = DCOuter2(dc1_a=DC1(x=1), dc1_b=DC1(x=1))
    with pytest.raises(ValueError, match="duplicate field name or alias 'x'"):
        _ = obj.to_dict()
    for d in [{'y': 1}, {'y': 1, 'x': 1}]:
        with pytest.raises(TypeError, match="duplicate field name or alias 'y'"):
            _ = DCOuter2.from_dict(d)

def test_to_dict_and_from_dict_alias() -> None:
    """Tests when both 'to_dict_alias' and 'from_dict_alias' are set for a DictDataclass field."""
    # distinct to_dict and from_dict aliases
    @dataclass
    class DC1(DictDataclass):
        x: int = field(metadata={'to_dict_alias': 'y', 'from_dict_alias': 'z'})
    settings = DC1._dict_dataclass_field_settings('x')
    assert settings._all_aliases == ['y', 'z']
    assert settings._to_dict_alias == 'y'
    assert settings._from_dict_aliases == ['z']
    assert settings._all_aliases_for_name('x') == ['y', 'z']
    obj = DC1(x=1)
    assert obj.to_dict() == {'y': 1}
    for key in ['x', 'y']:
        with pytest.raises(MissingRequiredFieldError, match=re.escape("'x' field (alias 'z') is required")):
            _ = DC1.from_dict({key: 1})
    assert DC1.from_dict({'z': 1}) == DC1(x=1)
    # same to_dict and from_dict aliases, unused alias
    @dataclass
    class DC2(DictDataclass):
        x: int = field(metadata={'alias': 'y', 'to_dict_alias': 'z', 'from_dict_alias': 'z'})
    settings = DC2._dict_dataclass_field_settings('x')
    assert settings._all_aliases == ['z']
    assert settings._to_dict_alias == 'z'
    assert settings._from_dict_aliases == ['z']
    assert settings._all_aliases_for_name('x') == ['z']
    obj = DC2(x=2)
    assert obj.to_dict() == {'z': 2}
    for key in ['x', 'y']:
        with pytest.raises(MissingRequiredFieldError, match=re.escape("'x' field (alias 'z') is required")):
            _ = DC2.from_dict({key: 1})
    assert DC2.from_dict({'z': 2}) == DC2(x=2)
    # same to_dict and from_dict aliases, same as field name
    @dataclass
    class DC3(DictDataclass):
        x: int = field(metadata={'to_dict_alias': 'x', 'from_dict_alias': 'x'})
    settings = DC3._dict_dataclass_field_settings('x')
    assert settings._all_aliases == ['x']
    assert settings._to_dict_alias == 'x'
    assert settings._from_dict_aliases == ['x']
    assert settings._all_aliases_for_name('x') == ['x']
    obj = DC3(x=3)
    assert obj.to_dict() == {'x': 3}
    assert DC3.from_dict({'x': 3}) == DC3(x=3)
    # swapped aliases from DC1
    @dataclass
    class DC4(DictDataclass):
        x: int = field(metadata={'to_dict_alias': 'z', 'from_dict_alias': 'y'})
    @dataclass
    class DCOuter(DictDataclass, flatten=True):
        dc1: DC1
        dc4: DC4
    obj = DCOuter(dc1=DC1(x=1), dc4=DC4(x=4))
    assert obj.to_dict() == {'y': 1, 'z': 4}
    assert DCOuter.from_dict({'y': 1, 'z': 4}) == DCOuter(dc1=DC1(x=4), dc4=DC4(x=1))

def test_typealias() -> None:
    """Tests a field whose type is defined as a type alias."""
    classes: list[type[DictDataclass]] = []
    # plain type alias
    IntAlias1 = int
    @dataclass
    class DC1(DictDataclass):
        x: IntAlias1  # type: ignore[valid-type]
    classes.append(DC1)
    # TypeAlias
    IntAlias2: TypeAlias = int
    @dataclass
    class DC2(DictDataclass):
        x: IntAlias2
    classes.append(DC2)
    if sys.version_info >= (3, 12):
        # 'type' keyword
        # type IntAlias3 = int
        # NOTE: ruff won't parse the line above without specifying version 3.12+, so simulate it as follows:
        import typing
        IntAlias3 = typing.TypeAliasType('IntAlias3', int)  # novermin
        @dataclass
        class DC3(DictDataclass):
            x: IntAlias3
        classes.append(DC3)
    for cls in classes:
        obj = cls(1)  # type: ignore[call-arg]
        assert obj.to_dict() == {'x': 1}
        assert cls.from_dict(obj.to_dict()) == obj

def test_list_subclass() -> None:
    """Tests a field whose type is a subclass of list."""
    d = {'xs': [1]}
    class IntList(list[int]):
        pass
    @dataclass
    class DC1(DictDataclass):
        xs: IntList
    obj = DC1(IntList([1]))
    _test_dict_round_trip(obj, d)
    class GenericList(list[T]):
        pass
    @dataclass
    class DC2(DictDataclass):
        xs: GenericList[int]
    obj = DC2(GenericList([1]))
    _test_dict_round_trip(obj, d)

def test_annotated_union() -> None:
    """Tests a field which is an Annotated union type."""
    @dataclass
    class DC1(DictDataclass):
        x: Annotated[Optional[int], Doc('x')]
    assert DC1.from_dict({'x': 1}) == DC1(1)
    assert DC1.from_dict({'x': None}) == DC1(None)
    with pytest.raises(FieldTypeValidationError, match="field 'x' .* does not match expected type"):
        _ = DC1.from_dict({'x': 'a'})
    @dataclass
    class DC2(DictDataclass):
        x: Annotated[int | str, Doc('x')]
    assert DC2.from_dict({'x': 1}) == DC2(1)
    assert DC2.from_dict({'x': 'a'}) == DC2('a')
    with pytest.raises(FieldTypeValidationError, match="field 'x' .* does not match expected type"):
        _ = DC2.from_dict({'x': 1.2})

def test_nested_annotated() -> None:
    """Tests the unusual case of nested Annotateds."""
    @dataclass
    class DC1(DictDataclass):
        x: Annotated[Annotated[int, Doc('inner')], Doc('outer')]
    assert DC1.from_dict({'x': 1}) == DC1(1)
    with pytest.raises(FieldTypeValidationError, match="field 'x' .* does not match expected type"):
        _ = DC1.from_dict({'x': 'a'})
    @dataclass
    class DC2(DictDataclass):
        x: Annotated[Optional[Annotated[int, Doc('inner')]], Doc('outer')]
    assert DC2.from_dict({'x': 1}) == DC2(1)
    assert DC2.from_dict({'x': None}) == DC2(None)
    with pytest.raises(FieldTypeValidationError, match="field 'x' .* does not match expected type"):
        _ = DC2.from_dict({'x': 'a'})
    @dataclass
    class DC3(DictDataclass):
        x: Optional[Annotated[Optional[int], Doc('x')]]
    assert DC3.from_dict({'x': 1}) == DC3(1)
    assert DC3.from_dict({'x': None}) == DC3(None)
    with pytest.raises(FieldTypeValidationError, match="field 'x' .* does not match expected type"):
        _ = DC3.from_dict({'x': 'a'})

@pytest.mark.parametrize('class_validate', [False, True])
@pytest.mark.parametrize('field_validate', [None, False, True])
def test_validate_basic(class_validate: bool, field_validate: Optional[bool]) -> None:
    """Tests the `validate` field and class settings."""
    @dataclass
    class DC(DictDataclass, validate=class_validate):
        x: int = field(metadata={'validate': field_validate})
    obj = DC(x=1)
    assert obj.x == 1
    d = obj.to_dict()
    assert d == {'x': 1}
    assert DC.from_dict(d) == obj
    d = {'x': '1'}
    validate_init = class_validate if (field_validate is None) else field_validate
    if validate_init:
        with raises_field_type_err(DC, 'x', int, '1'):
            _ = DC(x='1')  # type: ignore[arg-type]
        with raises_field_type_err(DC, 'x', int, '1'):
            _ = DC.from_dict(d)
    else:
        obj = DC(x='1')  # type: ignore[arg-type]
        assert obj.x == '1'  # type: ignore[comparison-overlap]
        d = obj.to_dict()
        assert d == {'x': '1'}
        assert DC.from_dict(d) == obj

def test_validate_nested() -> None:
    """Tests the `validate` class flag for a nested DictDataclass."""
    @dataclass
    class Inner(DictDataclass, validate=True):
        x: int
    @dataclass
    class OuterNoValidate(DictDataclass, validate=False):
        inner: Inner
    @dataclass
    class OuterValidate(DictDataclass, validate=True):
        inner: Inner
    d = {'inner': {'x': 1}}
    for cls in [OuterNoValidate, OuterValidate]:
        assert cls.from_dict(d) == cls(Inner(1))
    d = {'inner': {'x': '1'}}
    for cls in [OuterNoValidate, OuterValidate]:
        with pytest.raises(
            FieldTypeValidationError,
            match="field 'x' of .*Inner: value '1' does not match expected type int",
        ):
            _ = cls.from_dict(d)
    d = {'inner': 123}
    obj = OuterNoValidate.from_dict(d)
    assert obj.inner == 123  # type: ignore[comparison-overlap]
    with pytest.raises(
        FieldTypeValidationError,
        match="field 'inner' of .*OuterValidate: value 123 does not match expected type .*Inner",
    ):
        _ = OuterValidate.from_dict(d)
    inner = object()
    d = {'inner': inner}
    obj = OuterNoValidate.from_dict(d)
    assert obj.inner == inner
    with pytest.raises(
        FieldTypeValidationError,
        match="field 'inner' of .*OuterValidate: value .* does not match expected type .*Inner",
    ):
        _ = OuterValidate.from_dict(d)
    @dataclass
    class InnerNoValidate(Inner, validate=False):
        ...
    inner = InnerNoValidate('1')  # type: ignore[arg-type]
    assert inner.x == '1'  # type: ignore[comparison-overlap]
    d = {'inner': inner}
    for cls in [OuterNoValidate, OuterValidate]:
        assert cls.from_dict(d) == cls(inner)

@pytest.mark.parametrize('parent_validate', [MISSING, None, False, True])
@pytest.mark.parametrize('child_validate', [MISSING, None, False, True])
def test_validate_inherit(parent_validate: Any, child_validate: Any) -> None:
    """Tests passing the validate kwarg for subclass construction."""
    settings = DictDataclass._class_settings(base=ValidatedDataclass)
    assert settings == ValidatedDataclassSettings(validate=True)
    parent_kwargs = {} if (parent_validate is MISSING) else {'validate': parent_validate}
    child_kwargs = {} if (child_validate is MISSING) else {'validate': child_validate}
    @dataclass
    class DC1(DictDataclass, **parent_kwargs):
        ...
    @dataclass
    class DC2(DC1, **child_kwargs):
        ...
    if parent_validate is MISSING:
        parent_validate = True
    settings1 = DC1._class_settings(base=ValidatedDataclass)
    assert settings1 == ValidatedDataclassSettings(validate=parent_validate)
    if child_validate is MISSING:
        child_validate = parent_validate
    settings2 = DC2._class_settings(base=ValidatedDataclass)
    assert settings2 == ValidatedDataclassSettings(validate=child_validate)

def test_to_dict_override_class_settings() -> None:
    """Tests overriding class settings in to_dict."""
    @dataclass
    class DC(DictDataclass):
        x: Optional[int] = None
    obj = DC()
    assert obj.to_dict() == {}
    assert obj.to_dict(full=True) == {'x': None}
    assert obj.to_dict(suppress_defaults=False) == {'x': None}
    assert obj.to_dict(suppress_none=True) == {}
    assert obj.to_dict(suppress_defaults=False, suppress_none=True) == {}
    assert obj.to_dict(suppress_defaults=False, suppress_none=False) == {'x': None}
    assert obj.to_dict(full=False, suppress_defaults=False, suppress_none=False) == {'x': None}
    assert obj.to_dict(store_type='name') == {'type': 'DC'}
    assert obj.to_dict(full=True, store_type='name') == {'type': 'DC', 'x': None}
    with pytest.raises(
        TypeError,
        match=re.escape("DictDataclassSettings.__init__() got an unexpected keyword argument 'fake'"),
    ):
        _ = obj.to_dict(fake=True)
