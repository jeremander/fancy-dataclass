"""Benchmark comparisons between different serialization backends:

    - fancy_dataclass
    - pydantic
    - marshmallow
"""

from collections.abc import Callable
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any, Optional

import marshmallow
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

# MARSHMALLOW

@dataclass
class MMInt:
    x: int

@dataclass
class MMStr:
    x: str

@dataclass
class MMIntList:
    xs: list[int]

@dataclass
class MMAddress:
    street: str
    city: str
    zip_code: str

@dataclass(kw_only=True)
class MMUser:
    id: int
    name: str
    email: Optional[str] = None
    tags: list[str]
    scores: dict[str, float]
    address: MMAddress

class MMIntSchema(marshmallow.Schema):
    x = marshmallow.fields.Int()
    @marshmallow.post_load
    def make_obj(self, data: AnyDict, **kwargs: Any) -> MMInt:
        return MMInt(**data)

class MMStrSchema(marshmallow.Schema):
    x = marshmallow.fields.String()
    @marshmallow.post_load
    def make_obj(self, data: AnyDict, **kwargs: Any) -> MMStr:
        return MMStr(**data)

class MMIntListSchema(marshmallow.Schema):
    xs = marshmallow.fields.List(marshmallow.fields.Int())
    @marshmallow.post_load
    def make_obj(self, data: AnyDict, **kwargs: Any) -> MMIntList:
        return MMIntList(**data)

class MMAddressSchema(marshmallow.Schema):
    street = marshmallow.fields.String()
    city = marshmallow.fields.String()
    zip_code = marshmallow.fields.String()
    @marshmallow.post_load
    def make_obj(self, data: AnyDict, **kwargs: Any) -> MMAddress:
        return MMAddress(**data)

class MMUserSchema(marshmallow.Schema):
    id = marshmallow.fields.Int()
    name = marshmallow.fields.String()
    email = marshmallow.fields.String(allow_none=True)
    tags = marshmallow.fields.List(marshmallow.fields.String())
    scores = marshmallow.fields.Dict(keys=marshmallow.fields.String(), values=marshmallow.fields.Float())
    address = marshmallow.fields.Nested(MMAddressSchema)
    @marshmallow.post_load
    def make_obj(self, data: AnyDict, **kwargs: Any) -> MMUser:
        return MMUser(**data)

MMInt.schema = MMIntSchema()  # type: ignore[attr-defined]
MMStr.schema = MMStrSchema()  # type: ignore[attr-defined]
MMIntList.schema = MMIntListSchema()  # type: ignore[attr-defined]
MMAddress.schema = MMAddressSchema()  # type: ignore[attr-defined]
MMUser.schema = MMUserSchema()  # type: ignore[attr-defined]

MARSHMALLOW_MODEL_TYPES: dict[str, type] = {
    'int': MMInt,
    'str': MMStr,
    'int_list': MMIntList,
    'user': MMUser,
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
        def _from_json_string(json_str: str) -> None:
            cls.from_json_string(json_str)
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
        def _from_json_string(json_str: str) -> None:
            cls.model_validate_json(json_str)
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

# MARSHMALLOW

def marshmallow_impls() -> SimpleNamespace:
    # marshmallow does not seem to have a way to validate upon construction
    def from_dict(cls: type[Any]) -> Callable[[AnyDict], None]:
        def _from_dict(data: AnyDict) -> None:
            cls.schema.load(data)
        return _from_dict
    def from_json_string(cls: type[Any]) -> Callable[[str], None]:
        def _from_json_string(json_str: str) -> None:
            cls.schema.loads(json_str)
        return _from_json_string
    def to_dict(obj: Any) -> Callable[[], None]:
        cls = type(obj)
        def _to_dict() -> None:
            cls.schema.dump(obj)
        return _to_dict
    def to_json_string(obj: Any) -> Callable[[], None]:
        cls = type(obj)
        def _to_json_string() -> None:
            cls.schema.dumps(obj)
        return _to_json_string
    return SimpleNamespace(
        class_init=None,
        from_dict=from_dict,
        from_json_string=from_json_string,
        to_dict=to_dict,
        to_json_string=to_json_string,
    )

MARSHMALLOW_IMPLS = marshmallow_impls()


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

@dataclass
class _TestImplConfig:
    from_dict: Callable[[Any, AnyDict], object]
    to_kwargs: Callable[[Any], AnyDict]
    to_json_str: Callable[[Any], str]
    model_types: dict[str, type]
    impls: SimpleNamespace

    def get_test_impls(self) -> dict[str, Optional[Callable[[BenchmarkFixture, str, AnyDict], None]]]:
        def _test_class_init(benchmark: BenchmarkFixture, name: str, data: AnyDict) -> None:
            cls = self.model_types[name]
            obj = self.from_dict(cls, data)
            kwargs = self.to_kwargs(obj)
            benchmark(self.impls.class_init(cls), kwargs)
        def _test_from_dict(benchmark: BenchmarkFixture, name: str, data: AnyDict) -> None:
            cls = self.model_types[name]
            benchmark(self.impls.from_dict(cls), data)
        def _test_from_json_string(benchmark: BenchmarkFixture, name: str, data: AnyDict) -> None:
            cls = self.model_types[name]
            obj = self.from_dict(cls, data)
            json_str = self.to_json_str(obj)
            benchmark(self.impls.from_json_string(cls), json_str)
        def _test_to_dict(benchmark: BenchmarkFixture, name: str, data: AnyDict) -> None:
            cls = self.model_types[name]
            obj = self.from_dict(cls, data)
            benchmark(self.impls.to_dict(obj))
        def _test_to_json_string(benchmark: BenchmarkFixture, name: str, data: AnyDict) -> None:
            cls = self.model_types[name]
            obj = self.from_dict(cls, data)
            benchmark(self.impls.to_json_string(obj))
        return {
            'class_init': None if (self.impls.class_init is None) else _test_class_init,
            'from_dict': _test_from_dict,
            'from_json_string': _test_from_json_string,
            'to_dict': _test_to_dict,
            'to_json_string': _test_to_json_string,
        }

TEST_CONFIG = {
    'fancy_dataclass': _TestImplConfig(
        lambda cls, d: cls.from_dict(d),
        _dataclass_to_dict,
        lambda obj: obj.to_json_string(),
        FANCY_DATACLASS_MODEL_TYPES,
        FANCY_DATACLASS_IMPLS,
    ),
    'pydantic': _TestImplConfig(
        lambda cls, d: cls.model_validate(d),
        _base_model_to_dict,
        lambda obj: obj.model_dump_json(),
        PYDANTIC_MODEL_TYPES,
        PYDANTIC_IMPLS,
    ),
    'marshmallow': _TestImplConfig(
        lambda cls, d: cls.schema.load(d),
        _dataclass_to_dict,
        lambda obj: obj.schema.dumps(obj),
        MARSHMALLOW_MODEL_TYPES,
        MARSHMALLOW_IMPLS,
    ),
}

BACKENDS = list(TEST_CONFIG)

TEST_IMPLS = {backend: config.get_test_impls() for (backend, config) in TEST_CONFIG.items()}

TEST_FUNCS = [
    'class_init',
    'from_dict',
    'from_json_string',
    'to_dict',
    'to_json_string',
]


def _test_impl(benchmark: BenchmarkFixture, backend: str, name: str, data: str, test_func: str) -> None:
    if (func := TEST_IMPLS[backend][test_func]) is None:
        pytest.skip(f'{backend} has no impl for {test_func}')
    func(benchmark, name, TEST_DATA[name][data])

@pytest.mark.parametrize('backend', BACKENDS)
@pytest.mark.parametrize('data', list(TEST_DATA['int']))
@pytest.mark.parametrize('test_func', TEST_FUNCS)
def test_int(benchmark: BenchmarkFixture, backend: str, data: str, test_func: str) -> None:
    _test_impl(benchmark, backend, 'int', data, test_func)

@pytest.mark.parametrize('backend', BACKENDS)
@pytest.mark.parametrize('data', list(TEST_DATA['str']))
@pytest.mark.parametrize('test_func', TEST_FUNCS)
def test_str(benchmark: BenchmarkFixture, backend: str, data: str, test_func: str) -> None:
    _test_impl(benchmark, backend, 'str', data, test_func)

@pytest.mark.parametrize('backend', BACKENDS)
@pytest.mark.parametrize('data', list(TEST_DATA['int_list']))
@pytest.mark.parametrize('test_func', TEST_FUNCS)
def test_int_list(benchmark: BenchmarkFixture, backend: str, data: str, test_func: str) -> None:
    _test_impl(benchmark, backend, 'int_list', data, test_func)

@pytest.mark.parametrize('backend', BACKENDS)
@pytest.mark.parametrize('data', list(TEST_DATA['user']))
@pytest.mark.parametrize('test_func', TEST_FUNCS)
def test_user(benchmark: BenchmarkFixture, backend: str, data: str, test_func: str) -> None:
    _test_impl(benchmark, backend, 'user', data, test_func)
