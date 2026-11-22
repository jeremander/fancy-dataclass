"""Benchmark comparisons between fancy_dataclass and pydantic."""

from collections.abc import Callable
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any, Optional

import pydantic
import pytest
from pytest_benchmark.fixture import BenchmarkFixture

from fancy_dataclass.dict import AnyDict
from fancy_dataclass.json import JSONDataclass
from fancy_dataclass.utils import check_dataclass


#################
# MODEL CLASSES #
#################

# FANCY DATACLASS

@dataclass
class DCInt(JSONDataclass):
    x: int

@dataclass
class DCStr(JSONDataclass):
    x: str

@dataclass
class DCIntList(JSONDataclass):
    xs: list[int]

@dataclass
class DCAddress(JSONDataclass):
    street: str
    city: str
    zip_code: str

@dataclass(kw_only=True)
class DCUser(JSONDataclass):
    id: int
    name: str
    email: Optional[str] = None
    tags: list[str]
    scores: dict[str, float]
    address: DCAddress

def _dataclass_to_dict(obj: Any) -> AnyDict:
    check_dataclass(obj)
    return {name: getattr(obj, name) for name in obj.__dataclass_fields__}

FANCY_DATACLASS_MODEL_TYPES: dict[str, type[JSONDataclass]] = {
    'int': DCInt,
    'str': DCStr,
    'int_list': DCIntList,
    'user': DCUser,
}

# PYDANTIC

class BaseModel(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(strict=True)

class BMInt(BaseModel):
    x: int

class BMStr(BaseModel):
    x: str

class BMIntList(BaseModel):
    xs: list[int]

class BMAddress(BaseModel):
    street: str
    city: str
    zip_code: str

class BMUser(BaseModel):
    id: int
    name: str
    email: Optional[str] = None
    tags: list[str]
    scores: dict[str, float]
    address: BMAddress

def _base_model_to_dict(obj: BaseModel) -> AnyDict:
    return {name: getattr(obj, name) for name in type(obj).model_fields}

PYDANTIC_MODEL_TYPES: dict[str, type[BaseModel]] = {
    'int': BMInt,
    'str': BMStr,
    'int_list': BMIntList,
    'user': BMUser,
}


##################
# TEST FUNCTIONS #
##################

# FANCY DATACLASS

def fancy_dataclass_impls() -> SimpleNamespace:  # noqa: C901
    def class_init(cls: type[JSONDataclass]) -> Callable[[AnyDict], None]:
        def _class_init(kwargs: AnyDict) -> None:
            cls(**kwargs)
        return _class_init
    def from_dict(cls: type[JSONDataclass]) -> Callable[[AnyDict], None]:
        def _from_dict(data: AnyDict) -> None:
            cls.from_dict(data)
        return _from_dict
    def from_json_string(cls: type[JSONDataclass]) -> Callable[[str], None]:
        def _from_json_string(s: str) -> None:
            cls.from_json_string(s)
        return _from_json_string
    def to_dict(obj: JSONDataclass) -> Callable[[], None]:
        def _to_dict() -> None:
            obj.to_dict()
        return _to_dict
    def to_json_string(obj: JSONDataclass) -> Callable[[], None]:
        def _to_json_string() -> None:
            obj.to_json_string()
        return _to_json_string
    return SimpleNamespace(
        class_init=class_init,
        from_dict=from_dict,
        from_json_string=from_json_string,
        to_dict=to_dict,
        to_json_string=to_json_string,
    )

FANCY_DATACLASS_IMPLS = fancy_dataclass_impls()

def fancy_dataclass_test_impls() -> dict[str, Callable[[BenchmarkFixture, str, AnyDict], None]]:
    def _test_class_init(benchmark: BenchmarkFixture, name: str, data: AnyDict) -> None:
        cls = FANCY_DATACLASS_MODEL_TYPES[name]
        obj = cls.from_dict(data)
        kwargs = _dataclass_to_dict(obj)
        benchmark(FANCY_DATACLASS_IMPLS.class_init(cls), kwargs)
    def _test_from_dict(benchmark: BenchmarkFixture, name: str, data: AnyDict) -> None:
        cls = FANCY_DATACLASS_MODEL_TYPES[name]
        benchmark(FANCY_DATACLASS_IMPLS.from_dict(cls), data)
    def _test_from_json_string(benchmark: BenchmarkFixture, name: str, data: AnyDict) -> None:
        cls = FANCY_DATACLASS_MODEL_TYPES[name]
        obj = cls.from_dict(data)
        json_str = obj.to_json_string()
        benchmark(FANCY_DATACLASS_IMPLS.from_json_string(cls), json_str)
    def _test_to_dict(benchmark: BenchmarkFixture, name: str, data: AnyDict) -> None:
        cls = FANCY_DATACLASS_MODEL_TYPES[name]
        obj = cls.from_dict(data)
        benchmark(FANCY_DATACLASS_IMPLS.to_dict(obj))
    def _test_to_json_string(benchmark: BenchmarkFixture, name: str, data: AnyDict) -> None:
        cls = FANCY_DATACLASS_MODEL_TYPES[name]
        obj = cls.from_dict(data)
        benchmark(FANCY_DATACLASS_IMPLS.to_json_string(obj))
    return {
        'class_init': _test_class_init,
        'from_dict': _test_from_dict,
        'from_json_string': _test_from_json_string,
        'to_dict': _test_to_dict,
        'to_json_string': _test_to_json_string,
    }

FANCY_DATACLASS_TEST_IMPLS = fancy_dataclass_test_impls()

# PYDANTIC

def pydantic_impls() -> SimpleNamespace:  # noqa: C901
    def class_init(cls: type[BaseModel]) -> Callable[[AnyDict], None]:
        def _class_init(kwargs: AnyDict) -> None:
            cls(**kwargs)
        return _class_init
    def from_dict(cls: type[BaseModel]) -> Callable[[AnyDict], None]:
        def _from_dict(data: AnyDict) -> None:
            cls.model_validate(data)
        return _from_dict
    def from_json_string(cls: type[BaseModel]) -> Callable[[str], None]:
        def _from_json_string(s: str) -> None:
            cls.model_validate_json(s)
        return _from_json_string
    def to_dict(obj: BaseModel) -> Callable[[], None]:
        def _to_dict() -> None:
            obj.model_dump()
        return _to_dict
    def to_json_string(obj: BaseModel) -> Callable[[], None]:
        def _to_json_string() -> None:
            obj.model_dump_json()
        return _to_json_string
    return SimpleNamespace(
        class_init=class_init,
        from_dict=from_dict,
        from_json_string=from_json_string,
        to_dict=to_dict,
        to_json_string=to_json_string,
    )

PYDANTIC_IMPLS = pydantic_impls()

def pydantic_test_impls() -> dict[str, Callable[[BenchmarkFixture, str, AnyDict], None]]:
    def _test_class_init(benchmark: BenchmarkFixture, name: str, data: AnyDict) -> None:
        cls = PYDANTIC_MODEL_TYPES[name]
        obj = cls.model_validate(data, strict=True)
        kwargs = _base_model_to_dict(obj)
        benchmark(PYDANTIC_IMPLS.class_init(cls), kwargs)
    def _test_from_dict(benchmark: BenchmarkFixture, name: str, data: AnyDict) -> None:
        cls = PYDANTIC_MODEL_TYPES[name]
        benchmark(PYDANTIC_IMPLS.from_dict(cls), data)
    def _test_from_json_string(benchmark: BenchmarkFixture, name: str, data: AnyDict) -> None:
        cls = PYDANTIC_MODEL_TYPES[name]
        obj = cls.model_validate(data)
        json_str = obj.model_dump_json()
        benchmark(PYDANTIC_IMPLS.from_json_string(cls), json_str)
    def _test_to_dict(benchmark: BenchmarkFixture, name: str, data: AnyDict) -> None:
        cls = PYDANTIC_MODEL_TYPES[name]
        obj = cls.model_validate(data)
        benchmark(PYDANTIC_IMPLS.to_dict(obj))
    def _test_to_json_string(benchmark: BenchmarkFixture, name: str, data: AnyDict) -> None:
        cls = PYDANTIC_MODEL_TYPES[name]
        obj = cls.model_validate(data)
        benchmark(PYDANTIC_IMPLS.to_json_string(obj))
    return {
        'class_init': _test_class_init,
        'from_dict': _test_from_dict,
        'from_json_string': _test_from_json_string,
        'to_dict': _test_to_dict,
        'to_json_string': _test_to_json_string,
    }

PYDANTIC_TEST_IMPLS = pydantic_test_impls()


########
# DATA #
########

TEST_DATA: dict[str, dict[str, Any]] = {
    'int': {name: {'x': n} for (name, n) in [('0', 0), ('2 ** 30', 2 ** 30)]},
    'str': {
        name: {'x': s}
        for (name, s) in [("''", ''), ("'a'", 'a'), ("'a' * 100", 'a' * 100), ("'a' * 10_000", 'a' * 10_000)]
    },
    'int_list': {str(n): {'xs': list(range(n))} for n in [0, 1, 100, 10_000]},
    'user': {
        'ada': {
            'id': 1,
            'name': 'Ada Lovelace',
            'email': 'ada@example.com',
            'tags': ['math', 'poetry', 'engines'],
            'scores': {'a': 1.5, 'b': 2.5, 'c': 3.5},
            'address': {'street': '1 Main St', 'city': 'London', 'zip_code': '12345'},
        },
    },
}


#########
# TESTS #
#########

TEST_IMPLS = {
    'fancy_dataclass': FANCY_DATACLASS_TEST_IMPLS,
    'pydantic': PYDANTIC_TEST_IMPLS,
}

TEST_FUNCS = [
    'class_init',
    'from_dict',
    'from_json_string',
    'to_dict',
    'to_json_string',
]

for test_impls in TEST_IMPLS.values():
    assert set(TEST_FUNCS) == set(test_impls)


BACKENDS = ['fancy_dataclass', 'pydantic']

@pytest.mark.parametrize('backend', BACKENDS)
@pytest.mark.parametrize('data', list(TEST_DATA['int']))
@pytest.mark.parametrize('test_func', TEST_FUNCS)
def test_int(benchmark: BenchmarkFixture, backend: str, data: str, test_func: str) -> None:
    TEST_IMPLS[backend][test_func](benchmark, 'int', TEST_DATA['int'][data])

@pytest.mark.parametrize('backend', BACKENDS)
@pytest.mark.parametrize('data', list(TEST_DATA['str']))
@pytest.mark.parametrize('test_func', TEST_FUNCS)
def test_str(benchmark: BenchmarkFixture, backend: str, data: str, test_func: str) -> None:
    TEST_IMPLS[backend][test_func](benchmark, 'str', TEST_DATA['str'][data])

@pytest.mark.parametrize('backend', BACKENDS)
@pytest.mark.parametrize('data', list(TEST_DATA['int_list']))
@pytest.mark.parametrize('test_func', TEST_FUNCS)
def test_int_list(benchmark: BenchmarkFixture, backend: str, data: str, test_func: str) -> None:
    TEST_IMPLS[backend][test_func](benchmark, 'int_list', TEST_DATA['int_list'][data])

@pytest.mark.parametrize('backend', BACKENDS)
@pytest.mark.parametrize('data', list(TEST_DATA['user']))
@pytest.mark.parametrize('test_func', TEST_FUNCS)
def test_user(benchmark: BenchmarkFixture, backend: str, data: str, test_func: str) -> None:
    TEST_IMPLS[backend][test_func](benchmark, 'user', TEST_DATA['user'][data])


# --no-cov --benchmark-group-by param:test_func,func
# --no-cov --benchmark-group-by param:test_func,func,param:data
# --no-cov --benchmark-group-by func,param:data,param:test_func
# optionally: --benchmark-disable-gc --benchmark-save bench
