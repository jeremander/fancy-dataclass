from dataclasses import asdict, dataclass, field
from datetime import datetime
from io import StringIO
from pathlib import Path
from typing import ClassVar, Optional

import pytest
import sqlalchemy.orm

from fancy_dataclass import (
    CLIDataclass,
    ConfigDataclass,
    DictDataclass,
    JSONBaseDataclass,
    JSONDataclass,
    SQLDataclass,
    SubprocessDataclass,
    TOMLDataclass,
)
from fancy_dataclass.cli import CLIDataclassSettings
from fancy_dataclass.dict import DictDataclassSettings
from fancy_dataclass.mixin import DataclassMixin
from fancy_dataclass.settings import MixinSettings

from .test_cli import DC1


DEFAULT_MIXINS = [JSONDataclass, CLIDataclass, ConfigDataclass, SubprocessDataclass, TOMLDataclass]

TEST_DIR = Path(__file__).parent
PKG_DIR = TEST_DIR.parent


def test_multiple_inheritance() -> None:
    """Tests inheritance from multiple DataclassMixins."""
    @dataclass
    class DC1(CLIDataclass, JSONDataclass):
        x: int
    assert JSONDataclass.__settings_type__ is None
    assert DC1.__settings_type__ is None
    assert isinstance(DC1._class_settings(base=DictDataclass), DictDataclassSettings)
    assert isinstance(DC1._class_settings(base=CLIDataclass), CLIDataclassSettings)
    # alternatively, add in mixins dynamically with wrap_dataclass
    @dataclass
    class DC2:
        x: int
    DC2 = JSONDataclass.wrap_dataclass(CLIDataclass.wrap_dataclass(DC2))  # type: ignore[assignment]
    for cls in [DC1, DC2]:
        mro = cls.mro()
        assert mro.index(CLIDataclass) < mro.index(JSONDataclass)
        obj = cls(5)
        assert isinstance(obj, CLIDataclass)
        assert isinstance(obj, JSONDataclass)
        assert obj.to_json_string() == '{"x": 5}'
        _ = obj.make_parser().format_help()

def test_all_inheritance() -> None:
    """Tests a class that inherits from all the default DataclassMixins."""
    @dataclass
    class DC:
        x: int
    cls = DC
    for mixin_cls in DEFAULT_MIXINS:
        cls = mixin_cls.wrap_dataclass(cls, store_type='qualname')
    assert issubclass(cls, DC)
    mro = cls.mro()
    obj = cls(5)  # type: ignore[call-arg]
    settings = []
    for mixin_cls in DEFAULT_MIXINS:
        assert mixin_cls in mro
        assert isinstance(obj, mixin_cls)
    assert issubclass(cls, DataclassMixin)
    for base in mro:
        if getattr(base, '__settings_type__', None):
            settings.append(cls._class_settings(base=base))  # type: ignore[union-attr]
    assert len(set(settings)) == len(settings)

def test_invalid_inheritance() -> None:
    """Tests invalid inheritance (e.g. parent class before its subclass)."""
    # this order works
    @dataclass
    class DC(JSONDataclass, DictDataclass):
        pass
    assert issubclass(DC, DictDataclass)
    assert issubclass(DC, JSONDataclass)
    @dataclass
    class DC:
        pass
    DC1 = JSONDataclass.wrap_dataclass(DC)
    DC2 = DictDataclass.wrap_dataclass(DC1)
    # already a subclass, so wrapping does nothing
    assert DC2 is DC1
    # this order doesn't work
    with pytest.raises(TypeError, match='Cannot create a consistent'):
        @dataclass
        class DC(DictDataclass, JSONDataclass):  # type: ignore[metaclass]
            pass
    DC1 = DictDataclass.wrap_dataclass(DC)
    # this works because JSONDataclass is not a subclass of DC1
    DC2 = JSONDataclass.wrap_dataclass(DC1)
    assert issubclass(DC2, DictDataclass)
    assert issubclass(DC2, JSONDataclass)
    assert issubclass(DC2, DC1)
    assert DC2 is not DC1

def test_post_dataclass_wrap() -> None:
    """Tests behavior of `__post_dataclass_wrap__` with multiple inheritance."""
    class Mixin1(DataclassMixin):
        val: ClassVar[int]
        val1: ClassVar[int]
        @classmethod
        def __post_dataclass_wrap__(cls) -> None:
            super().__post_dataclass_wrap__()
            cls.val = 1
            cls.val1 = 1
    class Mixin2(DataclassMixin):
        val: ClassVar[int]
        val2: ClassVar[int]
        @classmethod
        def __post_dataclass_wrap__(cls) -> None:
            super().__post_dataclass_wrap__()
            cls.val = 2
            cls.val2 = 2
    @dataclass
    class DC1(Mixin1):
        ...
    assert DC1.val == 1
    @dataclass
    class DC12(Mixin1, Mixin2):
        ...
    assert DC12.val == 1  # first base takes priority
    assert DC12.val1 == 1
    assert DC12.val2 == 2

def test_settings_field_collision() -> None:
    """Tests multiple inheritance from `MixinSettings` classes with overlapping field names."""
    @dataclass
    class Settings1(MixinSettings):
        a: int = 1
    @dataclass
    class Settings2(MixinSettings):
        a: int = 2
        b: int = 3
    @dataclass
    class Settings3(Settings1, Settings2):
        ...
    assert list(Settings3.__dataclass_fields__) == ['a', 'b']
    assert Settings3() == Settings3(1, 3)
    class DC1(DataclassMixin):
        __settings_type__ = Settings1
    class DC2(DataclassMixin):
        __settings_type__ = Settings2
    err = "error reconciling base class settings for .*: duplicate field name 'a'"
    with pytest.raises(TypeError, match=err):
        class DC3(DC1, DC2):
            ...
    with pytest.raises(TypeError, match=err):
        class DC4(DC1, DC2):
            __settings_type__ = Settings2  # type: ignore[assignment]

def test_json_toml() -> None:
    """Tests inheritance from both JSONDataclass and TOMLDataclass."""
    dt = datetime.strptime('2024-01-01', '%Y-%m-%d')
    json_str = '{"dt": "2024-01-01T00:00:00"}'
    toml_str = 'dt = 2024-01-01T00:00:00\n'
    @dataclass
    class JSONTOMLDC(JSONDataclass, TOMLDataclass):
        dt: datetime
    @dataclass
    class TOMLJSONDC(TOMLDataclass, JSONDataclass):
        dt: datetime
    obj1 = JSONTOMLDC(dt)
    obj2 = TOMLJSONDC(dt)
    for obj in [obj1, obj2]:
        assert isinstance(obj.to_dict()['dt'], datetime)
        assert isinstance(obj, JSONDataclass)
        assert obj.to_json_string() == json_str
        assert isinstance(obj, TOMLDataclass)
        assert obj.to_toml_string() == toml_str
    # first class in inheritance list takes priority for saving/loading
    with StringIO() as sio:
        obj1.save(sio)
        sio.seek(0)
        assert type(obj1).from_json_string(sio.read()) == obj1
        sio.seek(0)
        assert type(obj1).load(sio) == obj1
    with StringIO() as sio:
        obj2.save(sio)
        sio.seek(0)
        assert type(obj2).from_toml_string(sio.read()) == obj2
        sio.seek(0)
        assert type(obj2).load(sio) == obj2

def test_cli_subprocess_dataclass(tmp_path: Path) -> None:
    """Tests subclassing both CLIDataclass and SubprocessDataclass."""
    # no name collision in field settings, so inheritance works OK
    class CLISubprocessDC(CLIDataclass, SubprocessDataclass):
        ...
    @dataclass
    class DC2(CLISubprocessDC, subproc_exec_name='prog'):
        a: int = field(default=1, metadata={'args': ['--a-value']})
        b: int = field(default=2, metadata={'subproc_option_name': 'b-value'})
        c: int = field(default=3)
        d: int = field(default=4, metadata={'args': ['--name1'], 'subproc_option_name': '--name2'})
    assert DC2(1, 2, 3, 4).get_args() == ['prog', '-a', '1', '--b-value', '2', '-c', '3', '--name2', '4']
    assert DC2.from_cli_args(['--a-value', '1', '-b', '2', '-c', '3', '--name1', '4']) == DC2(1, 2, 3, 4)
    @dataclass
    class DC3(DC1, SubprocessDataclass):
        prog: str = field(default='prog', metadata={'subproc_is_exec': True})
        # ensure the positional arg is positional for both argument parsing *and* subprocess output
        required_string: str = field(
            metadata={'args': ['required_string'], 'subproc_positional': True, 'help': 'a required string'},
        )
        # ensure the ignored value is excluded from both argument parsing *and* subprocess output
        ignored_value: str = field(
            default='ignored',
            metadata={'args': [], 'parse_exclude': True, 'subproc_exclude': True},
        )
    prog = str(tmp_path / 'prog.py')
    dc3 = DC3(
        required_string='positional',
        input_file='my_input',
        output_file='my_output',
        choice='a',
        optional='default',
        flag=True,
        extra_items=[],
        x=7,
        y=3.14,
        pair=(0,0),
        ignored_value='ignored',
        prog=prog,
    )
    assert dc3.get_executable() == prog
    assert dc3.get_args() == [
        prog, 'positional', '--input-file', 'my_input', '--output-file', 'my_output', '--choice', 'a', '--optional',
        'default', '--flag', '-x', '7', '-y', '3.14', '--pair', '0', '0',
    ]
    # create a script to run the CLIDataclass
    with open(prog, 'w') as f:
        print(f"""#!/usr/bin/env python3
import sys
sys.path.insert(0, {str(TEST_DIR)!r})
sys.path.insert(0, {str(PKG_DIR)!r})
from test_cli import DC1
DC1.main()""", file=f)
    Path(prog).chmod(0o770)
    # call the script with subprocess
    res = dc3.run_subprocess(capture_output=True, text=True)
    d = {key: val for (key, val) in asdict(dc3).items() if (key in DC1.__dataclass_fields__)}
    dc1 = DC1(**d)  # pyrefly: ignore[bad-argument-type]
    assert res.stdout.rstrip() == str(dc1)

def test_config_json_dataclass() -> None:
    """Tests subclassing both ConfigDataclass and JSONDataclass."""
    @dataclass
    class DC1(ConfigDataclass, JSONBaseDataclass):
        x: int
    assert DC1.from_dict({'x': 1}) == DC1(1)
    @dataclass
    class DC2(DC1):
        y: int
    assert DC2.from_dict({'x': 1, 'y': 2}) == DC2(1, 2)

def test_toml_json_dataclass() -> None:
    """Tests subclassing both TOMLDataclass and JSONDataclass."""
    @dataclass
    class DC1(TOMLDataclass, JSONDataclass):
        x: int
        y: Optional[int] = None
    obj = DC1(1)
    assert obj.to_dict() == {'x': 1, 'y': None}
    assert obj.to_toml_string() == 'x = 1\n# y = \n'
    assert obj.to_json_string() == '{"x": 1, "y": null}'

def test_json_cli_dataclass() -> None:
    """Tests subclassing both JSONDataclass and CLIDataclass."""
    @dataclass
    class DC1(JSONDataclass, CLIDataclass, prog='prog'):
        pass
    assert DC1._cli_dataclass_settings().prog == 'prog'
    @dataclass
    class DC2(CLIDataclass, prog='prog'):
        pass
    assert DC2._cli_dataclass_settings().prog == 'prog'
    @dataclass
    class DC3(JSONDataclass, DC2):
        pass
    assert DC3._cli_dataclass_settings().prog == 'prog'
    @dataclass
    class DC4(JSONDataclass, DC2, prog='new-prog'):
        pass
    assert DC4._cli_dataclass_settings().prog == 'new-prog'
    @dataclass
    class DC5(CLIDataclass, JSONDataclass, prog='prog'):
        pass
    assert DC5._cli_dataclass_settings().prog == 'prog'
    @dataclass
    class DC6(JSONBaseDataclass, CLIDataclass, prog='prog'):
        pass
    assert DC6._cli_dataclass_settings().prog == 'prog'
    @dataclass
    class DC7(CLIDataclass, JSONBaseDataclass, prog='prog'):
        pass
    assert DC7._cli_dataclass_settings().prog == 'prog'

def test_json_subprocess_dataclass() -> None:
    """Tests subclassing both JSONDataclass and SubprocessDataclass."""
    @dataclass
    class DC1(JSONDataclass, SubprocessDataclass):
        pass
    assert DC1._dict_dataclass_settings().store_type == 'off'
    assert DC1._subprocess_dataclass_settings().subproc_exec_name is None
    @dataclass
    class DC2(SubprocessDataclass, JSONDataclass):
        pass
    assert DC2._dict_dataclass_settings().store_type == 'off'
    assert DC2._subprocess_dataclass_settings().subproc_exec_name is None
    @dataclass
    class DC(JSONBaseDataclass):
        pass
    @dataclass
    class DC3(DC, SubprocessDataclass):
        pass
    assert DC3._dict_dataclass_settings().store_type == 'qualname'
    assert DC3._subprocess_dataclass_settings().subproc_exec_name is None
    @dataclass
    class DC4(SubprocessDataclass, DC):
        pass
    assert DC4._dict_dataclass_settings().store_type == 'qualname'
    assert DC4._subprocess_dataclass_settings().subproc_exec_name is None
    @dataclass
    class DC5(SubprocessDataclass, DC, store_type='off', subproc_exec_name='prog'):
        pass
    assert DC5._dict_dataclass_settings().store_type == 'off'
    assert DC5._subprocess_dataclass_settings().subproc_exec_name == 'prog'

def test_json_sql_dataclass() -> None:
    """Tests subclassing both JSONDataclass and SQLDataclass."""
    registry = sqlalchemy.orm.registry()
    assert len(registry.metadata.tables) == 0
    @dataclass
    class DC1(JSONDataclass, SQLDataclass, sql_registry=registry):
        pass
    assert list(registry.metadata.tables) == ['DC1']
    @dataclass
    class DC2(SQLDataclass, JSONDataclass, sql_registry=registry):
        pass
    assert list(registry.metadata.tables) == ['DC1', 'DC2']
