import argparse
from argparse import (
    ArgumentDefaultsHelpFormatter,
    ArgumentParser,
    HelpFormatter,
    Namespace,
    _ArgumentGroup,
    _SubParsersAction,
)
from collections.abc import Callable, Iterable, Iterator, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field
import re
import sys
from typing import Annotated, Any, Generic, Literal, NoReturn, Optional, TypeVar

import pytest
from typing_extensions import Doc

from fancy_dataclass.cli import CLIDataclass, CLIDataclassSettings
from fancy_dataclass.utils import TypeLike
from fancy_dataclass.versioned import Version


T = TypeVar('T')


@pytest.fixture(autouse=True, scope='module')
def patch_get_parser_kwargs() -> Iterator[None]:
    """Fixture which patches the CLIDataclassSettings._get_parser_kwargs method to set color=False, preventing color
    output in the help messages."""
    if sys.version_info < (3, 14):  # color kwarg not supported before this
        yield
    else:
        with pytest.MonkeyPatch.context() as mp:
            orig_get_parser_kwargs = CLIDataclassSettings._get_parser_kwargs
            def _get_parser_kwargs(obj: CLIDataclassSettings) -> dict[str, Any]:
                return {
                    **orig_get_parser_kwargs(obj),
                    'color': False,
                }
            mp.setattr(CLIDataclassSettings, '_get_parser_kwargs', _get_parser_kwargs)
            yield

def _fix_parser(parser: ArgumentParser) -> ArgumentParser:
    """Prevent parser from issuing SystemExit, and instead have it issue ValueError."""
    def _error(message: str) -> NoReturn:
        raise ValueError(message)
    def _print_help(parser: ArgumentParser) -> Callable[..., None]:
        def _raise_help() -> NoReturn:
            raise ValueError(parser.format_help())
        return _raise_help
    def _exit(parser: ArgumentParser) -> Any:
        def _raise_exit(status: int = 0, message: Optional[str] = None) -> NoReturn:
            raise ValueError(f'exit with status {status}: {message}')
        return _raise_exit
    parser.error = _error
    parser.print_help = _print_help(parser)
    parser.exit = _exit(parser)
    for action in getattr(parser._subparsers, '_actions', []):
        if isinstance(action, _SubParsersAction):
            for subparser in action.choices.values():
                _fix_parser(subparser)
    return parser

def check_invalid_args(cls: type[CLIDataclass], args: Optional[list[str]], match: Optional[str] = None) -> None:
    assert match, 'must provide an error pattern'
    parser = _fix_parser(cls.make_parser())
    with pytest.raises(ValueError, match=re.compile(match, re.DOTALL)):
        parser.parse_args(args=args)


@dataclass
class DC1(CLIDataclass):
    """An example of CLIDataclass."""
    required_string: str = field(metadata={'args': ['required_string'], 'help': 'a required string'})
    input_file: str = field(
        metadata={'args': ['-i', '--input-file'], 'help': 'input file', 'metavar': 'INFILE', 'group': 'IO arguments'}
    )
    output_file: str = field(
        metadata={'args': ['-o', '--output-file'], 'help': 'output file', 'metavar': 'OUTFILE', 'group': 'IO arguments'}
    )
    choice: str = field(default='a', metadata={'choices': ['a', 'b', 'c'], 'help': 'one of three choices'})
    optional: str = field(
        default='default',
        metadata={'nargs': '?', 'const': 'unspecified', 'help': 'optional argument'},
    )
    flag: bool = field(default=False, metadata={'help': 'activate flag'})
    extra_items: list[str] = field(default_factory=list, metadata={'nargs': '*', 'help': 'list of extra items'})
    x: int = field(default=7, metadata={'help': 'x value', 'group': 'numeric arguments', 'show_default': True})
    y: float = field(default=3.14, metadata={'help': 'y value', 'group': 'numeric arguments'})
    pair: tuple[int, int] = field(
        default=(0, 0),
        metadata={'nargs': 2, 'metavar': ('FIRST', 'SECOND'), 'help': 'pair of integers', 'group': 'numeric arguments'},
    )
    ignored_value: str = field(default='ignored', metadata={'args': [], 'parse_exclude': True})

    @classmethod
    def _parser_kwargs(cls) -> dict[str, Any]:
        return {**super()._parser_kwargs(), 'formatter_class': ArgumentDefaultsHelpFormatter}

    def run(self) -> None:
        print(self)

def test_cli_dataclass_help() -> None:
    """Tests equivalence of argparse-generated help string between a CLIDataclass and building the parser
    manually."""
    parser_kwargs: dict[str, Any] = {} if (sys.version_info < (3, 14)) else {'color': False}
    parser = ArgumentParser(description=DC1.__doc__, formatter_class=ArgumentDefaultsHelpFormatter, **parser_kwargs)
    parser.add_argument('required_string', help='a required string')
    io_group = parser.add_argument_group('IO arguments')
    io_group.add_argument('-i', '--input-file', required=True, metavar='INFILE', help='input file')
    io_group.add_argument('-o', '--output-file', required=True, metavar='OUTFILE', help='output file')
    parser.add_argument('--choice', default='a', choices=['a', 'b', 'c'], help='one of three choices')
    parser.add_argument('--optional', nargs='?', default='default', const='unspecified', help='optional argument')
    parser.add_argument('--flag', action='store_true', help='activate flag')
    parser.add_argument('--extra-items', nargs='*', default=[], help='list of extra items')
    num_group = parser.add_argument_group('numeric arguments')
    num_group.add_argument('-x', type=int, default=7, help='x value (default: 7)')
    num_group.add_argument('-y', type=float, default=3.14, help='y value')
    num_group.add_argument(
        '--pair',
        type=int,
        nargs=2,
        default=(0, 0),
        metavar=('FIRST', 'SECOND'),
        help='pair of integers',
    )
    dc1_parser = DC1.make_parser()
    assert parser.format_help() == dc1_parser.format_help()

def test_cli_dataclass_parse_valid(capsys: pytest.CaptureFixture[str]) -> None:
    """Tests that a CLIDataclass properly parses command-line arguments."""
    def _check_equivalent(args: list[str], obj: CLIDataclass) -> None:
        # take args directly
        obj1 = DC1.from_cli_args(args)
        assert obj1 == obj
        # implicitly take args from sys.argv
        argv = sys.argv[1:]
        sys.argv[1:] = args
        assert obj1 == obj
        # build parser and parse command-line args from sys.argv
        DC1.main()
        # since 'run' function prints the object, it should match
        captured = capsys.readouterr()
        assert captured.out.rstrip() == str(obj)
        sys.argv[1:] = argv
    args = ['positional_arg', '-i', 'my_input', '-o', 'my_output']
    obj = DC1(
        required_string='positional_arg',
        input_file='my_input',
        output_file='my_output',
        choice='a',
        optional='default',
        extra_items=[],
        x=7,
        y=3.14,
        pair=(0,0),
        ignored_value='ignored',
    )
    _check_equivalent(args, obj)
    args = [
        'positional_arg', '-x', '100', '-i', 'my_input', '-o', 'my_output', '--choice', 'b', '--flag', '--optional',
        '--extra-items', '1', '2', '3',
    ]
    obj = DC1(
        required_string='positional_arg',
        input_file='my_input',
        output_file='my_output',
        choice='b',
        flag=True,
        optional='unspecified',
        extra_items=['1', '2', '3'],
        x=100,
        y=3.14,
        pair=(0,0),
        ignored_value='ignored',
    )
    _check_equivalent(args, obj)
    args = [
        'positional_arg', '-x', '100', '-i', 'my_input', '-o', 'my_output', '--choice', 'b', '--optional', 'thing',
        '--extra-items', '1', '2', '3',
    ]
    obj = DC1(
        required_string='positional_arg',
        input_file='my_input',
        output_file='my_output',
        choice='b',
        optional='thing',
        extra_items=['1', '2', '3'],
        x=100,
        y=3.14,
        pair=(0,0),
        ignored_value='ignored',
    )
    _check_equivalent(args, obj)
    args = [
        'positional_arg', '-x', '100', '-i', 'my_input', '-o', 'my_output', '--optional',
        '--extra-items', '1', '2', '3', '--pair', '10', '20',
    ]
    obj = DC1(
        required_string='positional_arg',
        input_file='my_input',
        output_file='my_output',
        choice='a',
        optional='unspecified',
        extra_items=['1', '2', '3'],
        x=100,
        y=3.14,
        pair=(10, 20),
        ignored_value='ignored',
    )
    _check_equivalent(args, obj)

def test_cli_dataclass_parse_invalid() -> None:
    """Tests that a CLIDataclass errors on invalid command-line arguments."""
    # missing required option
    args = ['positional_arg', '-i', 'my_input']
    check_invalid_args(DC1, args, 'required: -o/--output-file')
    # missing required positional argument
    args = ['-i', 'my_input', '-o', 'my_output']
    check_invalid_args(DC1, args, 'required: required_string')
    # can't parse positional argument at the end of argument list
    args = ['-i', 'my_input', '-o', 'my_output', '--extra-items', 'a', 'b', 'positional_arg']
    check_invalid_args(DC1, args, 'required: required_string')
    # invalid type for integer argument
    args = ['positional_arg', '-i', 'my_input', '-o', 'my_output', '-x', 'a']
    check_invalid_args(DC1, args, "invalid int value: 'a'")
    # invalid choice
    args = ['positional_arg', '-i', 'my_input', '-o', 'my_output', '--choice', 'd']
    check_invalid_args(DC1, args, "invalid choice: 'd'")

def test_argparse_options() -> None:
    """Tests the behavior of various argparse options."""
    # explicit positional argument
    @dataclass
    class DC2(CLIDataclass):
        pos: int = field(metadata={'args': 'pos'})
    # implicit positional argument
    @dataclass
    class DC3(CLIDataclass):
        pos: int
    for cls in [DC2, DC3]:
        assert cls.from_cli_args(['1']).pos == 1
        check_invalid_args(cls, ['--pos', '1'], 'unrecognized arguments: --pos')
    # required option (no default value)
    @dataclass
    class DC4(CLIDataclass):
        opt: int = field(metadata={'args': '--opt'})
    @dataclass
    class DC5(CLIDataclass):
        opt: int = field(metadata={'args': ['-o', '--opt']})
    for cls in [DC4, DC5]:
        assert cls.from_cli_args(['--opt', '1']).opt == 1
        check_invalid_args(cls, ['--opt'], 'expected one argument')
        check_invalid_args(cls, ['--opt', 'a'], "invalid int value: 'a'")
    for args in [['1'], ['-o', '1'], ['-opt', '1']]:
        check_invalid_args(DC4, args, 'required: --opt')
    check_invalid_args(DC5, ['-opt', '1'], "invalid int value: 'pt'")
    check_invalid_args(DC5, ['1'], 'required: -o/--opt')
    assert DC5.from_cli_args(['-o', '1']).opt == 1
    # optional option
    @dataclass
    class DC6(CLIDataclass):
        opt: int = 42
    @dataclass
    class DC7(CLIDataclass):
        opt: int = field(default=42)
    for cls in [DC6, DC7]:
        assert cls.from_cli_args(['--opt', '1']).opt == 1
        assert cls.from_cli_args([]).opt == 42
        check_invalid_args(cls, ['--opt'], 'expected one argument')
        check_invalid_args(cls, ['-o', '1'], 'unrecognized arguments')
        check_invalid_args(cls, ['1'], 'unrecognized arguments')
    @dataclass
    class DC8(CLIDataclass):
        opt: int = field(default=42, metadata={'args': '--other'})
    assert DC8.from_cli_args(['--other', '1']).opt == 1
    assert DC8.from_cli_args([]).opt == 42
    check_invalid_args(DC8, ['--opt', '1'], 'unrecognized arguments')
    # optional option (Optional)
    @dataclass
    class DC9(CLIDataclass):
        opt: Optional[int]
    assert DC9.from_cli_args(['--opt', '1']).opt == 1
    assert DC9.from_cli_args([]).opt is None
    # boolean flag
    @dataclass
    class DC10(CLIDataclass):
        flag: bool
    @dataclass
    class DC11(CLIDataclass):
        flag: bool = False
    for cls in [DC10, DC11]:
        assert cls.from_cli_args(['--flag']).flag is True
        assert cls.from_cli_args([]).flag is False
    @dataclass
    class DC12(CLIDataclass):
        flag: bool = field(default=True, metadata={'action': 'store_false'})
    assert DC12.from_cli_args(['--flag']).flag is False
    assert DC12.from_cli_args([]).flag is True
    @dataclass
    class DC13(CLIDataclass):
        flag: bool = field(metadata={'action': 'store_false'})
    assert DC13.from_cli_args(['--flag']).flag is False
    assert DC13.from_cli_args([]).flag is True
    # store_const
    @dataclass
    class DC14(CLIDataclass):
        opt: Optional[int] = field(metadata={'action': 'store_const', 'const': 123})
    assert DC14.from_cli_args(['--opt']).opt == 123
    assert DC14.from_cli_args([]).opt is None
    check_invalid_args(DC14, ['--opt', '1'], 'unrecognized arguments')
    # nargs='?' with const
    @dataclass
    class DC15(CLIDataclass):
        opt: Optional[int] = field(metadata={'nargs': '?', 'const': 123})
    assert DC15.from_cli_args(['--opt', '1']).opt == 1
    assert DC15.from_cli_args(['--opt']).opt == 123
    assert DC15.from_cli_args([]).opt is None
    # positional list
    @dataclass
    class DC16(CLIDataclass):
        vals: list[int]
    assert DC16.from_cli_args([]).vals == []
    assert DC16.from_cli_args(['1', '2']).vals == [1, 2]
    check_invalid_args(DC16, ['1', 'a'], "invalid int value: 'a'")
    check_invalid_args(DC16, ['--vals', '1'], 'unrecognized arguments')
    # optional list
    @dataclass
    class DC17(CLIDataclass):
        vals: list[int] = field(default_factory=list)
    @dataclass
    class DC18(CLIDataclass):
        vals: list[int] = field(default_factory=list, metadata={'nargs': '+'})
    for cls in [DC17, DC18]:
        assert cls.from_cli_args([]).vals == []
        assert cls.from_cli_args(['--vals', '1']).vals == [1]
        assert cls.from_cli_args(['--vals', '1', '2']).vals == [1, 2]
        check_invalid_args(cls, ['--vals', '1', 'a'], "invalid int value: 'a'")
    assert DC17.from_cli_args(['--vals']).vals == []
    check_invalid_args(DC18, ['--vals'], 'at least one argument')
    # nontrivial union types not permitted
    @dataclass
    class DC19(CLIDataclass):
        pos: int | str
    with pytest.raises(TypeError, match='union type .+ not allowed'):
        _ = DC19.make_parser()
    # append action
    @dataclass
    class DC20(CLIDataclass):
        vals: list[int] = field(default_factory=list, metadata={'action': 'append'})
    assert DC20.from_cli_args([]).vals == []
    assert DC20.from_cli_args(['--vals', '1']).vals == [1]
    assert DC20.from_cli_args(['--vals', '1', '--vals', '2']).vals == [1, 2]
    # abbrevation works
    assert DC20.from_cli_args(['--val', '1', '--vals', '2']).vals == [1, 2]
    # integer nargs
    @dataclass
    class DC21(CLIDataclass):
        vals: list[int] = field(metadata={'nargs': 2})
    assert DC21.from_cli_args(['1', '2']).vals == [1, 2]
    check_invalid_args(DC21, [], 'required: vals')
    check_invalid_args(DC21, ['1'], 'required: vals')
    check_invalid_args(DC21, ['1', 'a'], "invalid int value: 'a'")
    check_invalid_args(DC21, ['1', '2', '3'], 'unrecognized arguments: 3')
    # explicit required flag (overrides default behavior)
    @dataclass
    class DC22(CLIDataclass):
        x: int = field(metadata={'required': False})
    with pytest.raises(TypeError, match="'required' is an invalid argument for positionals"):
        _ = DC22.from_cli_args([])
    @dataclass
    class DC23(CLIDataclass):
        x: int = field(metadata={'args': ['-x'], 'required': False})
    assert DC23.from_cli_args([]).x is None
    @dataclass
    class DC24(CLIDataclass):
        x: int = field(default=1, metadata={'args': ['-x'], 'required': True})
    check_invalid_args(DC24, [], 'required: -x')
    # optional option (Annotated Optional)
    @dataclass
    class DC25(CLIDataclass):
        opt: Annotated[Optional[int], Doc('annotated')]
    assert DC25.from_cli_args(['--opt', '1']).opt == 1
    assert DC25.from_cli_args([]).opt is None

def test_choices() -> None:
    """Tests how choices and Literal-typed fields are handled (including with compound types)."""
    @dataclass
    class DC1(CLIDataclass):
        x: int = field(metadata={'choices': (1, 2)})
    @dataclass
    class DC2(CLIDataclass):
        x: Literal[1, 2]
    for cls in [DC1, DC2]:
        assert cls.from_cli_args(['1']).x == 1
        check_invalid_args(cls, [], 'required: x')
        check_invalid_args(cls, ['a'], "invalid int value: 'a'")
        check_invalid_args(cls, ['0'], "invalid choice: '?0'?")
        check_invalid_args(cls, ["'1'"], "invalid int value: \"'1'\"")
        check_invalid_args(cls, ['"1"'], "invalid int value: '\"1\"'")
    # mixed types in Literal (not flexible enough to do coercion here)
    @dataclass
    class DC3(CLIDataclass):
        x: Literal[1, 'a']
    @dataclass
    class DC4(CLIDataclass):
        x: Literal['a', 1]
    for cls in [DC3, DC4]:
        check_invalid_args(cls, ['1'], "invalid choice: '1'")
        check_invalid_args(cls, ['b'], "invalid choice: 'b'")
        assert cls.from_cli_args(['a']).x == 'a'
    # override choices
    @dataclass
    class DC5(CLIDataclass):
        x: Literal['a', 'b'] = field(metadata={'choices': ['a', 'c']})
    assert DC5.from_cli_args(['a']).x == 'a'
    check_invalid_args(DC5, ['b'], "invalid choice: 'b'")
    # custom choice can be parsed, but it is not valid for the type
    with pytest.raises(TypeError, match="invalid value 'c'"):
        _ = DC5.from_cli_args(['c'])
    # optional Literal
    @dataclass
    class DC6(CLIDataclass):
        x: Optional[Literal['a', 'b']] = None
    assert DC6.from_cli_args([]).x is None
    assert DC6.from_cli_args(['-x', 'a']).x == 'a'
    check_invalid_args(DC6, ['-x', 'c'], "invalid choice: 'c'")
    # list of Literal
    @dataclass
    class DC7(CLIDataclass):
        x: list[Literal['a', 'b']] = field(default_factory=list, metadata={'nargs': '*'})
    assert DC7.from_cli_args([]).x == []
    assert DC7.from_cli_args(['-x']).x == []
    assert DC7.from_cli_args(['-x', 'a']).x == ['a']
    assert DC7.from_cli_args(['-x', 'a', 'b']).x == ['a', 'b']
    check_invalid_args(DC7, ['-x', 'c'], "invalid choice: 'c'")
    check_invalid_args(DC7, ['-x', 'a', 'b', 'c'], "invalid choice: 'c'")
    # Union with Literal
    @dataclass
    class DC8(CLIDataclass):
        x: int | Literal['a', 'b']
    with pytest.raises(TypeError, match='union type .* not allowed'):
        _ = DC8.make_parser()

def test_string_field_annotations() -> None:
    """Tests what happens when CLIDataclass field annotations are strings."""
    @dataclass
    class DCInner(CLIDataclass):
        a: 'str' = 'a'
    assert DCInner.args_to_dict(Namespace()) == {}
    assert DCInner.from_cli_args([]) == DCInner('a')
    assert DCInner.args_to_dict(Namespace(a='b')) == {'a': 'b'}
    assert DCInner.from_cli_args(['-a', 'b']) == DCInner('b')
    @dataclass
    class DCOuter(CLIDataclass):
        inner: 'DCInner' = field(default_factory=DCInner)
    assert DCOuter.args_to_dict(Namespace()) == {}
    assert DCOuter.from_cli_args([]) == DCOuter(DCInner('a'))
    assert DCOuter.args_to_dict(Namespace(a='b')) == {'a': 'b'}
    assert DCOuter.from_cli_args(['-a', 'b']) == DCOuter(DCInner('b'))
    @dataclass
    class DCOuter(CLIDataclass):
        x: 'int'
        flag: 'bool' = False
        val: 'Optional[str]' = None
        inner: 'Optional[DCInner]' = None
    assert DCOuter.args_to_dict(Namespace(x=5, a='b')) == {'x': 5, 'a': 'b'}
    obj = DCOuter.from_cli_args(['5', '--val', 'abc', '-a', 'b'])
    assert obj.x == 5
    assert obj.flag is False
    assert obj.val == 'abc'
    assert isinstance(obj.inner, DCInner)
    assert obj.inner.a == 'b'
    @dataclass
    class DCInnerSub(DCInner):  # subclass of DCInner
        b: 'str' = 'b'
    @dataclass
    class DCOuter(CLIDataclass):
        inner: 'Optional[DCInnerSub]' = None
    obj = DCOuter.from_cli_args(['-a', 'x', '-b', 'y'])
    assert obj == DCOuter(inner=DCInnerSub(a='x', b='y'))

def test_nested_name_collision() -> None:
    """Tests what happens when name collisions occur with nested CLIDataclasses."""
    # name collision between inner and outer dataclass
    @dataclass
    class DCInner(CLIDataclass):
        x: int = 1
        y: int = 2
    @dataclass
    class DCOuter(CLIDataclass):
        x: int = 3
        z: int = 4
        inner: DCInner = field(default_factory=DCInner)
    with pytest.raises(ValueError, match="duplicate destination field 'x'"):
        _ = DCOuter.make_parser()
    # name collision between two inner dataclasses
    @dataclass
    class DCInner1(CLIDataclass):
        x: int = 1
    @dataclass
    class DCInner2(CLIDataclass):
        x: int = 2
    @dataclass
    class DCOuter(CLIDataclass):
        inner1: DCInner1 = field(default_factory=DCInner1)
        inner2: DCInner2 = field(default_factory=DCInner2)
    with pytest.raises(ValueError, match="duplicate destination field 'x'"):
        _ = DCOuter.make_parser()
    # same as above, but changing the CLI argument name
    @dataclass
    class DCInner1(CLIDataclass):
        x: int = field(default=1, metadata={'args': ['--x1']})
    @dataclass
    class DCInner2(CLIDataclass):
        x: int = field(default=2, metadata={'args': ['--x2']})
    @dataclass
    class DCOuter(CLIDataclass):
        inner1: DCInner1 = field(default_factory=DCInner1)
        inner2: DCInner2 = field(default_factory=DCInner2)
    with pytest.raises(ValueError, match="duplicate destination field 'x'"):
        _ = DCOuter.make_parser()
    # same as above, but also using the 'dest' metadata to disambiguate fields with the same name
    @dataclass
    class DCInner1(CLIDataclass):
        x: int = field(default=1, metadata={'args': ['--x1'], 'dest': 'x1'})
    @dataclass
    class DCInner2(CLIDataclass):
        x: int = field(default=2, metadata={'args': ['--x2'], 'dest': 'x2'})
    @dataclass
    class DCOuter(CLIDataclass):
        inner1: DCInner1 = field(default_factory=DCInner1)
        inner2: DCInner2 = field(default_factory=DCInner2)
    help_str = DCOuter.make_parser().format_help()
    assert re.search(r'.*--x1\s+X1\s+--x2\s+X2.*', help_str)
    assert DCOuter.from_cli_args(['--x1', '5', '--x2', '6']) == DCOuter(DCInner1(5), DCInner2(6))  # type: ignore[arg-type]

def test_positional() -> None:
    """Tests positional argument."""
    @dataclass
    class DCPos(CLIDataclass):
        pos_arg: str
    help_str = DCPos.make_parser().format_help()
    assert 'pos_arg' in help_str
    assert DCPos.from_cli_args(['a']) == DCPos('a')
    check_invalid_args(DCPos, ['--pos-arg', 'a'], 'unrecognized arguments: --pos-arg')

def test_groups() -> None:
    """Tests the behavior of groups and nested groups."""
    # basic group
    @dataclass
    class DCGroup1(CLIDataclass):
        """Docstring for DCGroup1."""
        x: int = field(metadata={'group': 'xy group'})
        y: int = field(default=2, metadata={'help': 'y value', 'group': 'xy group'})
    help_str = DCGroup1.make_parser().format_help()
    assert isinstance(DCGroup1.__doc__, str)
    assert DCGroup1.__doc__ in help_str
    assert re.search(r'xy group:\s+x\s+-y Y\s+y value', help_str)
    assert DCGroup1.from_cli_args(['1']) == DCGroup1(1, 2)
    # basic group with nested CLIDataclass
    @dataclass
    class DCGroupXY(CLIDataclass):
        """Docstring for DCGroupXY."""
        x: int
        y: int = field(default=2, metadata={'help': 'y value'})
    @dataclass
    class DCGroup2(CLIDataclass):
        """Docstring for DCGroup2."""
        # NOTE: 'help' field is ignored in favor of DCGroupXY's docstring
        xy: DCGroupXY = field(metadata={'help': 'group for x and y', 'group': 'xy group'})
    help_str = DCGroup2.make_parser().format_help()
    assert isinstance(DCGroup2.__doc__, str)
    assert DCGroup2.__doc__ in help_str
    assert re.search(r'xy group:\s+Docstring for DCGroupXY\.\s+x\s+-y Y\s+y value', help_str)
    assert DCGroup2.from_cli_args(['1']).xy == DCGroupXY(1, 2)
    @dataclass
    class DCGroupXY2(DCGroupXY, help_descr="Special group."):
        """Docstring for DCGroupXY2."""
    @dataclass
    class DCGroup3(CLIDataclass):
        """Docstring for DCGroup3."""
        xy: DCGroupXY2 = field(metadata={'group': 'xy group'})
    help_str = DCGroup3.make_parser().format_help()
    assert isinstance(DCGroup3.__doc__, str)
    assert DCGroup3.__doc__ in help_str
    assert re.search(r'xy group:\s+Special group\.\s+x\s+-y Y\s+y value', help_str)
    assert DCGroup3.from_cli_args(['1']).xy == DCGroupXY2(1, 2)
    # doubly nested group (not allowed)
    @dataclass
    class DCGroupWXY1(CLIDataclass):
        w: str
        xy: DCGroupXY = field(metadata={'group': 'xy group'})
    @dataclass
    class DCGroup4(CLIDataclass):
        wxy: DCGroupWXY1 = field(metadata={'group': 'wxy group'})
    with pytest.raises(ValueError, match='nested argument groups are not allowed'):
        _ = DCGroup4.make_parser()
    # group with nested CLIDataclass is OK
    @dataclass
    class DCGroupWXY2(CLIDataclass):
        w: str = field(metadata={'help': 'w value'})
        xy: DCGroupXY
    @dataclass
    class DCGroup5(CLIDataclass):
        wxy: DCGroupWXY2 = field(metadata={'group': 'wxy group'})
    help_str = DCGroup5.make_parser().format_help()
    assert re.search('wxy group', help_str)
    assert re.search(r'w\s+w value\s+x\s+-y Y\s+y value', help_str)

def test_exclusive_groups() -> None:
    """Tests the behavior of exclusive groups and nested exclusive groups."""
    # basic exclusive group
    @dataclass
    class DCExcGroup1(CLIDataclass):
        """Docstring."""
        x: int = field(default=1, metadata={'exclusive_group': 'xy group'})
        y: int = field(default=2, metadata={'help': 'y value', 'exclusive_group': 'xy group'})
    help_str = DCExcGroup1.make_parser().format_help()
    assert isinstance(DCExcGroup1.__doc__, str)
    assert DCExcGroup1.__doc__ in help_str
    assert re.search(r'-x X\s+-y Y\s+y value', help_str)
    # exclusive group does not appear as a distinct group in the help
    assert 'xy group' not in help_str
    assert DCExcGroup1.from_cli_args([]) == DCExcGroup1(1, 2)
    assert DCExcGroup1.from_cli_args(['-x', '101']) == DCExcGroup1(101, 2)
    check_invalid_args(DCExcGroup1, ['-x', '101', '-y', '102'], 'not allowed with argument -x')
    # field can't be part of both a group and an exclusive group
    @dataclass
    class DCExcGroup2(CLIDataclass):
        x: int = field(default=1, metadata={'group': 'xy group', 'exclusive_group': 'exc'})
        y: int = field(default=2, metadata={'group': 'xy group', 'exclusive_group': 'exc'})
    with pytest.raises(ValueError, match='both group and exclusive_group'):
        _ = DCExcGroup2.make_parser()
    # exclusive group arguments must be optional
    @dataclass
    class DCExcGroup3(CLIDataclass):
        x: int = field(metadata={'exclusive_group': 'group'})
    with pytest.raises(ValueError, match='must be optional'):
        _ = DCExcGroup3.make_parser()
    # exclusive group with only one field is OK
    @dataclass
    class DCExcGroup4(CLIDataclass):
        x: int = field(default=1, metadata={'help': 'x value', 'exclusive_group': 'x group'})
    help_str = DCExcGroup4.make_parser().format_help()
    assert re.search(r'-x X\s+x value', help_str)
    # exclusive group with nested CLIDataclass
    @dataclass
    class DCExcGroupXY(CLIDataclass):
        x: int = field(default=1)
        y: int = field(default=2, metadata={'help': 'y value'})
    @dataclass
    class DCExcGroup4(CLIDataclass):
        """Docstring."""
        xy: DCExcGroupXY = field(metadata={'help': 'group for x and y', 'exclusive_group': 'xy group'})
    assert DCExcGroup4.make_parser().format_help() == DCExcGroup1.make_parser().format_help()
    assert DCExcGroup4.from_cli_args(['-x', '101']).xy == DCExcGroupXY(101, 2)
    check_invalid_args(DCExcGroup4, ['-x', '101', '-y', '102'], 'not allowed with argument -x')
    # doubly nested exclusive group (not allowed)
    @dataclass
    class DCExcGroupWXY1(CLIDataclass):
        xy: DCExcGroupXY = field(metadata={'exclusive_group': 'xy group'})
        w: str = field(default='w', metadata={'help': 'w value'})
    @dataclass
    class DCExcGroup5(CLIDataclass):
        wxy: DCExcGroupWXY1 = field(metadata={'exclusive_group': 'wxy group'})
    with pytest.raises(ValueError, match='nested exclusive groups are not allowed'):
        _ = DCExcGroup5.make_parser()
    # exclusive group with nested CLIDataclass is OK
    @dataclass
    class DCExcGroupWXY2(CLIDataclass):
        xy: DCExcGroupXY
        w: str = field(default='w', metadata={'help': 'w value'})
    @dataclass
    class DCExcGroup6(CLIDataclass):
        wxy: DCExcGroupWXY2 = field(metadata={'exclusive_group': 'wxy group'})
    help_str = DCExcGroup6.make_parser().format_help()
    assert re.search(r'x X\s+-y Y\s+y value\s+-w W\s+w value', help_str)
    assert 'wxy group' not in help_str
    assert DCExcGroup6.from_cli_args(['-w', '100']).wxy == DCExcGroupWXY2(DCExcGroupXY(1, 2), '100')
    check_invalid_args(DCExcGroup6, ['-x', '101', '-y', '102'], 'not allowed with argument -x')
    check_invalid_args(DCExcGroup6, ['-w', '100', '-x', '101'], 'not allowed with argument -w')
    # exclusive group within a regular group (OK)
    @dataclass
    class DCExcGroup7(CLIDataclass):
        wxy: DCExcGroupWXY1 = field(metadata={'group': 'wxy group'})
    help_str = DCExcGroup7.make_parser().format_help()
    assert 'wxy group' in help_str
    assert re.search(r'-x X\s+-y Y\s+y value\s+-w W\s+w value', help_str)
    assert DCExcGroup7.from_cli_args(['-w', '100', '-x', '101']).wxy == DCExcGroupWXY1(DCExcGroupXY(101, 2), '100')
    check_invalid_args(DCExcGroup7, ['-x', '101', '-y', '102'], 'not allowed with argument -x')
    # regular group within an exclusive group (not allowed)
    @dataclass
    class DCGroupWXY(CLIDataclass):
        xy: DCExcGroupXY = field(metadata={'group': 'xy group'})
        w: str = field(default='w', metadata={'help': 'w value'})
    @dataclass
    class DCExcGroup8(CLIDataclass):
        wxy: DCGroupWXY = field(metadata={'exclusive_group': 'wxy group'})
    # an exclusive group is a group, so cannot have a nested group within it
    with pytest.raises(ValueError, match='nested argument groups are not allowed'):
        _ = DCExcGroup8.make_parser()

def test_nested() -> None:
    """Tests the behavior of nested CLIDataclasses."""
    @dataclass
    class X(CLIDataclass):
        x: int
    @dataclass
    class A(CLIDataclass):
        vals: list[X]
    # list of nested CLIDataclass not allowed
    with pytest.raises(ValueError, match='list of X not allowed'):
        _ = A.make_parser()
    @dataclass
    class XY(CLIDataclass):
        x: int
        y: int
    @dataclass
    class B(CLIDataclass):
        val: XY
    # nested fields get added to parser
    assert B.from_cli_args(['1', '2']) == B(XY(1, 2))
    @dataclass
    class C(CLIDataclass):
        vals: list[XY]
    with pytest.raises(ValueError, match='list of XY not allowed'):
        _ = C.make_parser()
    # optional type OK
    @dataclass
    class D(CLIDataclass):
        val: Optional[X]
    help_str = D.make_parser().format_help()
    # x is a positional arg even though it is optional, because the inner class makes it positional
    # TODO: should this be changed?
    assert re.search(r'positional arguments:\s+x\s+', help_str)
    assert D.from_cli_args(['1']) == D(X(1))
    check_invalid_args(D, [], 'arguments are required: x')
    @dataclass
    class E(CLIDataclass):
        val: None | X
    help_str = E.make_parser().format_help()
    assert re.search(r'positional arguments:\s+x\s+', help_str)
    assert E.from_cli_args(['1']) == E(X(1))
    check_invalid_args(E, [], 'arguments are required: x')
    # duplicate positional args
    @dataclass
    class F(CLIDataclass):
        val1: Optional[X]
        val2: None | X
    with pytest.raises(ValueError, match="duplicate positional argument 'x'"):
        _ = F.make_parser()
    # nontrivial union not permitted
    @dataclass
    class G(CLIDataclass):
        val: str | X
    with pytest.raises(TypeError, match='union type .+ not allowed'):
        _ = G.make_parser()
    @dataclass
    class H(CLIDataclass):
        val: X | XY
    with pytest.raises(TypeError, match='union type .+ not allowed'):
        _ = H.make_parser()

def test_subcommand(capsys: pytest.CaptureFixture[str]) -> None:
    """Tests the behavior of subcommands."""
    @dataclass
    class Sub1(CLIDataclass):
        """First subcommand"""
        x1: int
        y1: int
        def run(self) -> None:
            print(self.__class__.__name__)
    assert Sub1.__settings__ is None
    settings = Sub1._class_settings(base=CLIDataclass)
    assert isinstance(settings, CLIDataclassSettings)
    assert settings.command_name == 'sub1'
    assert Sub1.subcommand_field_name is None
    assert Sub1(1, 2).subcommand_name is None
    @dataclass
    class Sub2(CLIDataclass, command_name='my-subcommand'):
        """Second subcommand"""
        x2: int
        y2: str = 'abc'
    settings = Sub2._class_settings(base=CLIDataclass)
    assert isinstance(settings, CLIDataclassSettings)
    assert settings.command_name == 'my-subcommand'
    assert Sub2.subcommand_field_name is None
    assert Sub2(1, 2).subcommand_name is None  # type: ignore[arg-type]
    # multiple subcommands not allowed
    with pytest.raises(TypeError, match='multiple fields .* registered as subcommands'):
        @dataclass
        class DCSub1(CLIDataclass):
            sub1: Sub1 = field(metadata={'subcommand': True})
            sub2: Sub2 = field(metadata={'subcommand': True})
    # subcommand must be CLIDataclass or union thereof
    with pytest.raises(TypeError, match='type must be a CLIDataclass or Union thereof'):
        @dataclass
        class DCSub2(CLIDataclass):
            x: int = field(metadata={'subcommand': True})
    with pytest.raises(TypeError, match='type must be a CLIDataclass or Union thereof'):
        @dataclass
        class DCSub3(CLIDataclass):
            x: Sub1 | int = field(metadata={'subcommand': True})
    # one subcommand with extra top-level fields
    @dataclass
    class DCSub4(CLIDataclass):
        subcommand: Sub1 = field(metadata={'subcommand': True})
        # positional arg in addition to subparser is allowed, though it's weird
        # NOTE: this must be provided *before* the subcommand, since those get processed last
        x: int = field(metadata={'help': 'x value'})
        y: int = 2
    settings = DCSub4._class_settings(base=CLIDataclass)
    assert isinstance(settings, CLIDataclassSettings)
    assert settings.command_name == 'dc-sub4'
    assert DCSub4.subcommand_field_name == 'subcommand'
    assert DCSub4.subcommand_dest_name == '_subcommand_DCSub4'
    assert DCSub4(Sub1(1, 2), 1).subcommand_name == 'sub1'
    help_str = DCSub4.make_parser().format_help()
    assert re.search(
        r'positional arguments:.+x\s+x value\s+subcommand\s+sub1\s+first subcommand\s+option.+-y Y',
        help_str,
        re.DOTALL,
    )
    check_invalid_args(DCSub4, [], 'the following arguments are required: x, subcommand')
    check_invalid_args(DCSub4, ['5'], 'the following arguments are required: subcommand')
    check_invalid_args(DCSub4, ['sub1', '-h'], "invalid int value: 'sub1'")
    check_invalid_args(DCSub4, ['5', 'sub1', '-h'], r'usage:.*First subcommand.*x1\s+y1')
    check_invalid_args(DCSub4, ['5', 'sub1'], 'the following arguments are required: x1, y1')
    check_invalid_args(DCSub4, ['5', 'sub1', '1'], 'the following arguments are required: y1')
    check_invalid_args(DCSub4, ['a', 'sub1', '1', '2'], "argument x: invalid int value: 'a'")
    assert DCSub4.from_cli_args(['5', 'sub1', '1', '2']) == DCSub4(Sub1(1, 2), 5)
    # union subcommand
    @dataclass
    class DCSub5(CLIDataclass):
        option: Sub1 | Sub2 = field(metadata={'subcommand': True, 'help': 'choose a subcommand'})
        x: int = 1
    settings = DCSub5._class_settings(base=CLIDataclass)
    assert isinstance(settings, CLIDataclassSettings)
    assert settings.command_name == 'dc-sub5'
    assert DCSub5.subcommand_field_name == 'option'
    assert DCSub5(Sub1(1, 2)).subcommand_name == 'sub1'
    assert DCSub5(Sub2(1, 2)).subcommand_name == 'my-subcommand'  # type: ignore[arg-type]
    help_str = DCSub5.make_parser().format_help()
    assert re.search(
        (
            r'positional arguments:.+choose a subcommand\s+sub1\s+first subcommand'
            r'\s+my-subcommand\s+second subcommand.+-x X'
        ),
        help_str,
        re.DOTALL,
    )
    for args in [[], ['-x', '5']]:
        check_invalid_args(DCSub5, args, 'the following arguments are required: option')
    check_invalid_args(DCSub5, ['sub1'], 'required: x1, y1')
    check_invalid_args(DCSub5, ['sub1', '1'], 'required: y1')
    check_invalid_args(DCSub5, ['sub1', '1', '2', '3'], 'unrecognized arguments: 3')
    check_invalid_args(DCSub5, ['sub2'], "invalid choice: 'sub2'")
    check_invalid_args(DCSub5, ['my-subcommand'], 'required: x2')
    assert DCSub5.from_cli_args(['sub1', '1', '2']) == DCSub5(Sub1(1, 2))
    assert DCSub5.from_cli_args(['my-subcommand', '5', '--y2', 'xyz']) == DCSub5(Sub2(5, 'xyz'))
    # parent parser's options must come before subparser invocation
    assert DCSub5.from_cli_args(['-x', '5', 'sub1', '1', '2']) == DCSub5(Sub1(1, 2), 5)
    check_invalid_args(DCSub5, ['sub1', '1', '2', '-x', '5'], 'unrecognized arguments: -x 5')
    assert DCSub5.from_cli_args(['my-subcommand', '1']) == DCSub5(Sub2(1, 'abc'))
    assert DCSub5.from_cli_args(['-x', '5', 'my-subcommand', '1', '--y2', 'def']) == DCSub5(Sub2(1, 'def'), 5)
    # default implementation of `CLIDataclass.run`
    DCSub5.main(['sub1', '1', '2'])
    assert capsys.readouterr().out == 'Sub1\n'
    with pytest.raises(NotImplementedError):
        DCSub5.main(['my-subcommand', '1'])
    # duplicate subcommand name
    @dataclass
    class Sub3(CLIDataclass, command_name='sub1'):
        ...
    with pytest.raises(TypeError, match="duplicate command name 'sub1' in subcommand field 'sub'"):
        @dataclass
        class DCSub6(CLIDataclass):
            sub: Sub1 | Sub3 = field(metadata={'subcommand': True})
    # empty argument set is OK
    @dataclass
    class DCSub7(CLIDataclass):
        subcommand: Sub3 = field(metadata={'subcommand': True})
    check_invalid_args(DCSub7, [], 'the following arguments are required: subcommand')
    check_invalid_args(DCSub7, ['sub'], 'invalid choice')
    assert DCSub7.from_cli_args(['sub1']) == DCSub7(Sub3())
    # subparser with group
    @dataclass
    class Sub4(CLIDataclass):
        """Fourth subcommand"""
        x: int = field(metadata={'group': 'number group'})
        y: int = field(metadata={'group': 'number group'})
    @dataclass
    class DCSub8(CLIDataclass):
        sub: Sub4 = field(metadata={'subcommand': True})
    # check the subparser's help string
    check_invalid_args(DCSub8, ['sub4', '-h'], r'-h, --help.*number group:\s+x\s+y')
    # override help strings
    @dataclass
    class Sub5(CLIDataclass, help_descr='Full help.'):
        """Fifth subcommand"""
    @dataclass
    class DCSub9(CLIDataclass):
        sub: Sub5 = field(metadata={'subcommand': True})
    check_invalid_args(DCSub9, ['sub5', '-h'], r'Full help\.')
    check_invalid_args(DCSub9, ['-h'], r'full help(?!\.)')  # trailing period stripped off
    @dataclass
    class Sub6(CLIDataclass, help_descr_brief='brief help'):
        """Sixth subcommand"""
    @dataclass
    class DCSub10(CLIDataclass):
        sub: Sub6 = field(metadata={'subcommand': True})
    check_invalid_args(DCSub10, ['sub6', '-h'], 'Sixth subcommand')
    check_invalid_args(DCSub10, ['-h'], 'brief help')
    # null docstring and no overriding of help strings
    @dataclass
    class Sub7(CLIDataclass):
        ...
    @dataclass
    class DCSub11(CLIDataclass):
        sub: Sub7 = field(metadata={'subcommand': True})
    # NOTE: dataclass synthesizes a docstring automatically (this may be unexpected)
    check_invalid_args(DCSub11, ['sub7', '-h'], r'Sub7\(\)')
    check_invalid_args(DCSub11, ['-h'], r'sub7\(\)')
    # customize help formatter
    @dataclass
    class DCSub12(CLIDataclass, formatter_class=ArgumentDefaultsHelpFormatter):
        sub: Sub7 = field(metadata={'subcommand': True})
    p = DCSub12.make_parser()
    assert p.formatter_class is ArgumentDefaultsHelpFormatter
    # subparser adopts parent's formatter_class by default
    assert isinstance(p._subparsers, _ArgumentGroup)
    action = p._subparsers._actions[1]
    assert isinstance(action, _SubParsersAction)
    assert action.choices['sub7'].formatter_class is ArgumentDefaultsHelpFormatter
    @dataclass
    class Sub8(CLIDataclass, formatter_class=HelpFormatter):
        ...
    @dataclass
    class DCSub13(CLIDataclass, formatter_class=ArgumentDefaultsHelpFormatter):
        sub: Sub8 = field(metadata={'subcommand': True})
    p = DCSub13.make_parser()
    assert isinstance(p._subparsers, _ArgumentGroup)
    assert p.formatter_class is ArgumentDefaultsHelpFormatter
    action = p._subparsers._actions[1]
    assert isinstance(action, _SubParsersAction)
    assert action.choices['sub8'].formatter_class is HelpFormatter
    # Annotated union
    @dataclass
    class DCSub14(CLIDataclass):
        option: Annotated[Sub1 | Sub2, Doc('annotated')] = field(
            metadata={'subcommand': True, 'help': 'choose a subcommand'}
        )
    settings = DCSub14._class_settings(base=CLIDataclass)
    assert isinstance(settings, CLIDataclassSettings)
    assert settings.command_name == 'dc-sub14'
    assert DCSub14.subcommand_field_name == 'option'
    assert DCSub14(Sub1(1, 2)).subcommand_name == 'sub1'
    assert DCSub14(Sub2(1, 2)).subcommand_name == 'my-subcommand'  # type: ignore[arg-type]
    help_str = DCSub14.make_parser().format_help()
    assert re.search('first subcommand.*second subcommand', help_str, re.DOTALL)

def test_boolean_flag() -> None:  # novermin
    """Tests the behavior of boolean fields in a CLIDataclass."""
    @dataclass
    class DCFlagDefaultFalse(CLIDataclass):
        flag: bool = False
    @dataclass
    class DCFlagNoDefault(CLIDataclass):
        flag: bool
    # required=True is ignored for boolean flag
    @dataclass
    class DCFlagRequired(CLIDataclass):
        flag: bool = field(default=False, metadata={'required': True})
    for cls in [DCFlagDefaultFalse, DCFlagNoDefault, DCFlagRequired]:
        assert cls.from_cli_args([]).flag is False
        assert cls.from_cli_args(['--flag']).flag is True
    # default of True not permitted with action='store_true' (the default)
    @dataclass
    class DCFlagDefaultTrue(CLIDataclass):
        flag: bool = True
    with pytest.raises(ValueError, match='cannot use default value of True'):
        _ = DCFlagDefaultTrue.make_parser()
    @dataclass
    class DCFlagDefaultTrueActionFalse(CLIDataclass):
        flag: bool = field(default=True, metadata={'action': 'store_false'})
    assert DCFlagDefaultTrueActionFalse.from_cli_args([]).flag is True
    assert DCFlagDefaultTrueActionFalse.from_cli_args(['--flag']).flag is False
    # default of False not permitted with action='store_false'
    @dataclass
    class DCFlagDefaultFalseActionFalse(CLIDataclass):
        flag: bool = field(default=False, metadata={'action': 'store_false'})
    with pytest.raises(ValueError, match='cannot use default value of False'):
        _ = DCFlagDefaultFalseActionFalse.make_parser()
    # action must be 'store_true' or 'store_false'
    @dataclass
    class DCFlagActionStore(CLIDataclass):
        flag: bool = field(default=False, metadata={'action': 'store'})
    with pytest.raises(ValueError, match="invalid action 'store'"):
        _ = DCFlagActionStore.make_parser()
    @dataclass
    class DCBooleanOptionalActionFalse(CLIDataclass):
        flag: bool = field(default=False, metadata={'action': argparse.BooleanOptionalAction})
    assert DCBooleanOptionalActionFalse.from_cli_args([]).flag is False
    assert DCBooleanOptionalActionFalse.from_cli_args(['--flag']).flag is True
    assert DCBooleanOptionalActionFalse.from_cli_args(['--no-flag']).flag is False
    @dataclass
    class DCBooleanOptionalActionTrue(CLIDataclass):
        flag: bool = field(default=True, metadata={'action': argparse.BooleanOptionalAction})
    with pytest.raises(ValueError, match='cannot use default value of True'):
        _ = DCBooleanOptionalActionTrue.make_parser()

def test_count_action() -> None:
    """Tests the 'count' action of a field."""
    @dataclass
    class DCCount(CLIDataclass):
        verbose: int = field(default=0, metadata={'action': 'count', 'args': ['-v']})
    assert DCCount.from_cli_args([]).verbose == 0
    assert DCCount.from_cli_args(['-v']).verbose == 1
    assert DCCount.from_cli_args(['-vvv']).verbose == 3
    # use the wrong field type for the 'count' action
    @dataclass
    class DCCountBool(CLIDataclass):
        verbose: bool = field(default=False, metadata={'action': 'count', 'args': ['-v']})
    with pytest.raises(ValueError, match="invalid action 'count' for boolean flag field 'verbose'"):
        _ = DCCountBool.make_parser()

def test_type_metadata() -> None:
    """Tests the behavior of using the "type" entry in the field metadata."""
    @dataclass
    class DCTypeMismatch(CLIDataclass):
        x: int = field(default=1, metadata={'type': str})
    assert DCTypeMismatch.from_cli_args([]).x == 1
    assert DCTypeMismatch.from_cli_args(['-x', '1']).x == '1'  # type: ignore[comparison-overlap]
    @dataclass
    class DCTypeCallable(CLIDataclass):
        x: int = field(metadata={'type': lambda x: int(x) + 1})
    assert DCTypeCallable.from_cli_args(['1']).x == 2
    def positive_int(s: str) -> int:
        x = int(s)
        if x < 0:
            raise ValueError('negative number')
        return x
    @dataclass
    class DCTypeCallable(CLIDataclass):
        x: int = field(metadata={'type': positive_int})
    assert DCTypeCallable.from_cli_args(['0']).x == 0
    check_invalid_args(DCTypeCallable, ['a'], "invalid positive_int value: 'a'")
    check_invalid_args(DCTypeCallable, ['-1'], "invalid positive_int value: '-1'")

def test_nested_subcommand_name_collision() -> None:
    """Tests what happens when there are duplicate field names across subcommands."""
    # nested fields have duplicate names, but it's OK since subcommands are mutually exclusive
    @dataclass
    class Sub1(CLIDataclass, command_name='sub1'):
        x: int = 1
    @dataclass
    class Sub2(CLIDataclass, command_name='sub2'):
        x: int = 2
    @dataclass
    class DCOuter(CLIDataclass):
        subcommand: Sub1 | Sub2 = field(metadata={'subcommand': True})
    assert DCOuter.from_cli_args(['sub1', '-x', '5']) == DCOuter(Sub1(x=5))
    assert DCOuter.from_cli_args(['sub2', '-x', '5']) == DCOuter(Sub2(x=5))
    # setting 'dest' is not necessary, but it's OK to do
    @dataclass
    class Sub1(CLIDataclass, command_name='sub1'):
        x: int = field(default=1, metadata={'dest': 'x1'})
    @dataclass
    class Sub2(CLIDataclass, command_name='sub2'):
        x: int = field(default=2, metadata={'dest': 'x2'})
    @dataclass
    class DCOuter(CLIDataclass):
        subcommand: Sub1 | Sub2 = field(metadata={'subcommand': True})
    assert DCOuter.from_cli_args(['sub1', '-x', '5']) == DCOuter(Sub1(x=5))
    assert DCOuter.from_cli_args(['sub2', '-x', '5']) == DCOuter(Sub2(x=5))
    # subcommand field cannot collide with a field in the parent parser
    @dataclass
    class Sub2(CLIDataclass, command_name='sub2'):
        y: int = 2
    @dataclass
    class DCOuter(CLIDataclass):
        subcommand: Sub1 | Sub2 = field(metadata={'subcommand': True})
        y: int = 0
    with pytest.raises(ValueError, match="duplicate destination field 'y'"):
        _ = DCOuter.make_parser()
    # disambiguating with the argument name is insufficient
    @dataclass
    class Sub2(CLIDataclass, command_name='sub2'):
        y: int = field(default=2, metadata={'args': ['--y2']})
    @dataclass
    class DCOuter(CLIDataclass):
        subcommand: Sub1 | Sub2 = field(metadata={'subcommand': True})
        y: int = 0
    with pytest.raises(ValueError, match="duplicate destination field 'y'"):
        _ = DCOuter.make_parser()
    # disambiguating with 'dest' makes it work (even if argument name is the same)
    @dataclass
    class Sub2(CLIDataclass, command_name='sub2'):
        y: int = field(default=2, metadata={'dest': 'y2'})
    @dataclass
    class DCOuter(CLIDataclass):
        subcommand: Sub1 | Sub2 = field(metadata={'subcommand': True})
        y: int = 0
    assert DCOuter.from_cli_args(['sub2', '-y', '5']) == DCOuter(Sub2(y=5), y=0)
    assert DCOuter.from_cli_args(['-y', '1', 'sub2', '-y', '5']) == DCOuter(Sub2(y=5), y=1)

def test_doubly_nested_subcommand() -> None:
    """Tests behavior of a doubly nested subcommand."""
    @dataclass
    class DC00(CLIDataclass, command_name='cmd00'):
        ...
    @dataclass
    class DC01(CLIDataclass, command_name='cmd01'):
        ...
    @dataclass
    class DC0(CLIDataclass, command_name='cmd0'):
        subcommand: DC00 | DC01 = field(metadata={'subcommand': True})
    @dataclass
    class DC10(CLIDataclass, command_name='cmd10'):
        ...
    @dataclass
    class DC11(CLIDataclass, command_name='cmd11'):
        ...
    @dataclass
    class DC1(CLIDataclass, command_name='cmd1'):
        subcommand: DC10 | DC11 = field(metadata={'subcommand': True})
    @dataclass
    class DCSingle(CLIDataclass):
        subcommand: DC0 = field(metadata={'subcommand': True})
    @dataclass
    class DCDouble(CLIDataclass):
        subcommand: DC0 | DC1 = field(metadata={'subcommand': True})
    check_invalid_args(DCSingle, ['cmd0'], 'arguments are required: subcommand')
    assert DCSingle.from_cli_args(['cmd0', 'cmd00']) == DCSingle(DC0(DC00()))
    assert DCSingle.from_cli_args(['cmd0', 'cmd01']) == DCSingle(DC0(DC01()))
    check_invalid_args(DCDouble, ['cmd0'], 'arguments are required: subcommand')
    assert DCDouble.from_cli_args(['cmd0', 'cmd00']) == DCDouble(DC0(DC00()))
    assert DCDouble.from_cli_args(['cmd1', 'cmd10']) == DCDouble(DC1(DC10()))

def test_optional_subcommand() -> None:
    """Tests behavior of optional subcommands."""
    @dataclass
    class X(CLIDataclass):
        ...
    @dataclass
    class Y(CLIDataclass):
        ...
    # optional with default of None
    @dataclass
    class A1(CLIDataclass):
        sub: Optional[X] = field(default=None, metadata={'subcommand': True})
    assert A1.from_cli_args([]) == A1(None)
    assert A1.from_cli_args(['x']) == A1(X())
    @dataclass
    class A2(CLIDataclass):
        sub: Optional[X | Y] = field(default=None, metadata={'subcommand': True})
    for A in [A1, A2]:
        assert A.from_cli_args([]) == A(None)
        assert A.from_cli_args(['x']) == A(X())
    # optional with subcommand default
    @dataclass
    class B1(CLIDataclass):
        sub: Optional[X] = field(default_factory=X, metadata={'subcommand': True})
    @dataclass
    class B2(CLIDataclass):
        sub: Optional[X | Y] = field(default_factory=X, metadata={'subcommand': True})
    for B in [B1, B2]:
        assert B.from_cli_args([]) == B(X())
        assert B.from_cli_args(['x']) == B(X())
    # optional with no default
    @dataclass
    class C1(CLIDataclass):
        sub: Optional[X] = field(metadata={'subcommand': True})
    @dataclass
    class C2(CLIDataclass):
        sub: Optional[X | Y] = field(metadata={'subcommand': True})
    for C in [C1, C2]:
        assert C.from_cli_args([]) == C(None)
        assert C.from_cli_args(['x']) == C(X())
    # optional with required=True
    @dataclass
    class D1(CLIDataclass):
        sub: Optional[X] = field(metadata={'required': True, 'subcommand': True})
    @dataclass
    class D2(CLIDataclass):
        sub: Optional[X | Y] = field(metadata={'required': True, 'subcommand': True})
    for D in [D1, D2]:
        check_invalid_args(D, [], 'arguments are required: sub')
        assert D.from_cli_args(['x']) == D(X())
    # optional with additional optional field
    @dataclass
    class E1(CLIDataclass):
        sub: Optional[X] = field(default=None, metadata={'subcommand': True})
        val: Optional[int] = field(default=None)
    @dataclass
    class E2(CLIDataclass):
        sub: Optional[X | Y] = field(default=None, metadata={'subcommand': True})
        val: Optional[int] = field(default=None)
    for E in [E1, E2]:
        assert E.from_cli_args([]) == E(None, None)
        assert E.from_cli_args(['x']) == E(X(), None)
        assert E.from_cli_args(['--val', '1']) == E(None, 1)
        assert E.from_cli_args(['--val', '1', 'x']) == E(X(), 1)
        check_invalid_args(E, ['x', '--val', '1'], 'unrecognized arguments: --val 1')
    # non-optional with default
    @dataclass
    class F1(CLIDataclass):
        sub: X = field(default_factory=X, metadata={'subcommand': True})
    @dataclass
    class F2(CLIDataclass):
        sub: X | Y = field(default_factory=X, metadata={'subcommand': True})
    for F in [F1, F2]:
        assert F.from_cli_args([]) == F(X())
        assert F.from_cli_args(['x']) == F(X())
    # non-optional with required=False
    @dataclass
    class G1(CLIDataclass):
        sub: X = field(metadata={'required': False, 'subcommand': True})
    @dataclass
    class G2(CLIDataclass):
        sub: X | Y = field(metadata={'required': False, 'subcommand': True})
    for G in [G1, G2]:
        with pytest.raises(ValueError, match="'sub' field cannot set required=False"):
            _ = G.make_parser()

def test_subcommand_run(capsys: pytest.CaptureFixture[str]) -> None:
    class CLIDC(CLIDataclass):
        def run(self) -> None:
            print('abc')
    @dataclass
    class X(CLIDC):
        ...
    @dataclass
    class A(CLIDataclass):
        sub: Optional[X] = field(default=None, metadata={'subcommand': True})
    obj = A.from_cli_args([])
    assert obj == A(None)
    X.main([])
    assert capsys.readouterr().out.strip() == 'abc'
    with pytest.raises(NotImplementedError):
        A.main([])
    A.main(['x'])
    assert capsys.readouterr().out.strip() == 'abc'

def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    # display version
    @dataclass
    class DCV1(CLIDataclass, version=1):
        ...
    assert DCV1.from_cli_args([]) == DCV1()
    check_invalid_args(DCV1, ['--version'], 'exit with status 0')
    assert capsys.readouterr().out.strip() == '1'
    # include required argument and 'prog' placeholder
    @dataclass
    class DCV2(CLIDataclass, prog='myprog', version='2.0'):
        x: int
    check_invalid_args(DCV2, [], 'required: x')
    check_invalid_args(DCV2, ['--version'], 'exit with status 0')
    assert capsys.readouterr().out.strip() == 'myprog 2.0'
    @dataclass
    class DCV3(CLIDataclass, version=Version((3, 7))):
        ...
    assert DCV3.from_cli_args([]) == DCV3()
    check_invalid_args(DCV3, ['--version'], 'exit with status 0')
    assert capsys.readouterr().out.strip() == '3.7'

def test_show_default() -> None:
    @dataclass
    class DCInvalid(CLIDataclass):
        x: int = field(metadata={'help': 'required int', 'show_default': True})
    with pytest.raises(ValueError, match="cannot use show_default=True for field 'x' since it has no default"):
        _ = DCInvalid.make_parser()
    @dataclass
    class DCInner(CLIDataclass, show_default=True):
        x: int = field(default=1, metadata={'help': 'an int'})
        y: str = field(default='abc', metadata={'help': 'a str', 'show_default': False})
        z: float = field(default=3.14, metadata={'show_default': True})
    @dataclass
    class DCDefault(CLIDataclass):
        a: int = field(metadata={'help': 'required int'})
        b: int = field(default=1, metadata={'help': 'int with default', 'show_default': True})
        c: int = field(default_factory=lambda: 2, metadata={'help': 'int with default factory', 'show_default': True})
        inner: DCInner = field(default_factory=DCInner)
    parser = DCDefault.make_parser()
    lines = parser.format_help().splitlines()
    for pattern in [
        r'a\s+required int',
        r'-b B\s+int with default \(default: 1\)',
        r'-c C\s+int with default factory \(default: 2\)',
        r'-x X\s+an int \(default: 1\)',
        r'-y Y\s+a str',
        r'-z Z\s+\(default: 3.14\)',
    ]:
        r = re.compile(r'\s*' + pattern)
        assert any(r.fullmatch(line) for line in lines)

def test_optional_list() -> None:
    @dataclass
    class DC1(CLIDataclass):
        strings: Optional[list[str]] = field(default=None, metadata={'nargs': '*'})
    assert DC1.from_cli_args([]) == DC1(None)
    assert DC1.from_cli_args(['--strings']) == DC1([])
    assert DC1.from_cli_args(['--strings', 'abc']) == DC1(['abc'])
    assert DC1.from_cli_args(['--strings', 'abc', 'def']) == DC1(['abc', 'def'])
    @dataclass
    class DC2(CLIDataclass):
        strings: Optional[list[str]] = field(default=None, metadata={'nargs': '+'})
    assert DC2.from_cli_args([]) == DC2(None)
    check_invalid_args(DC2, ['--strings'], 'expected at least one argument')
    assert DC2.from_cli_args(['--strings', 'abc']) == DC2(['abc'])
    assert DC2.from_cli_args(['--strings', 'abc', 'def']) == DC2(['abc', 'def'])

def test_tuple() -> None:
    """Tests fields with a tuple type."""
    @dataclass
    class DC0(CLIDataclass):
        tup: tuple[()] = field(default=())
    assert DC0.from_cli_args([]) == DC0()
    assert DC0.from_cli_args(['--tup']) == DC0()
    check_invalid_args(DC0, ['--tup', '1'], 'unrecognized arguments: 1')
    @dataclass
    class DC1(CLIDataclass):
        tup: tuple[int] = field(default=(1,))
    assert DC1.from_cli_args([]) == DC1(tup=(1,))
    check_invalid_args(DC1, ['--tup'], 'expected 1 argument')
    assert DC1.from_cli_args(['--tup', '2']) == DC1(tup=(2,))
    check_invalid_args(DC1, ['--tup', 'a'], "argument --tup: invalid int value: 'a'")
    check_invalid_args(DC1, ['--tup', '2', '3'], 'unrecognized arguments: 3')
    @dataclass
    class DC2Int(CLIDataclass):
        tup: tuple[int, int] = field(default=(1, 2))
    assert DC2Int.from_cli_args([]) == DC2Int(tup=(1, 2))
    check_invalid_args(DC2Int, ['--tup'], 'expected 2 arguments')
    check_invalid_args(DC2Int, ['--tup', '1'], 'expected 2 arguments')
    assert DC2Int.from_cli_args(['--tup', '2', '3']) == DC2Int(tup=(2, 3))
    check_invalid_args(DC2Int, ['--tup', '2', 'a'], "argument --tup: invalid int value: 'a'")
    check_invalid_args(DC2Int, ['--tup', '1', '2', '3'], 'unrecognized arguments: 3')
    @dataclass
    class DCVarInt(CLIDataclass):
        tup: tuple[int, ...] = field(default=(1,))
    assert DCVarInt.from_cli_args([]) == DCVarInt(tup=(1,))
    assert DCVarInt.from_cli_args(['--tup']) == DCVarInt(tup=())
    assert DCVarInt.from_cli_args(['--tup', '2']) == DCVarInt(tup=(2,))
    assert DCVarInt.from_cli_args(['--tup', '2', '3']) == DCVarInt(tup=(2, 3))
    check_invalid_args(DCVarInt, ['--tup', 'a'], "argument --tup: invalid int value: 'a'")
    check_invalid_args(DCVarInt, ['--tup', '2', 'a'], "argument --tup: invalid int value: 'a'")
    @dataclass
    class DC2IntStr(CLIDataclass):
        tup: tuple[int, str] = field(default=(1, 'a'))
    with pytest.raises(TypeError, match='arguments to tuple type must all be the same in CLIDataclass field'):
        _ = DC2IntStr.from_cli_args([])

@pytest.mark.parametrize('coll_type', [
    Sequence,
    Iterable,
    AbstractSet,
    set,
])
def test_misc_collections(coll_type: TypeLike) -> None:
    """Tests fields with non-standard collection types."""
    tp = set if (coll_type in [set, AbstractSet]) else list
    @dataclass
    class DC(CLIDataclass):
        vals: coll_type[int] = field(default_factory=tp)  # type: ignore[valid-type]
    assert DC.from_cli_args([]) == DC()
    assert DC.from_cli_args(['--vals', '1']) == DC(tp([1]))
    assert DC.from_cli_args(['--vals', '1', '2']) == DC(tp([1, 2]))

def test_annotated_doc() -> None:
    """Tests that Annotated/Doc gives rise to a help string."""
    # display version
    @dataclass
    class DCDoc1(CLIDataclass):
        x: Annotated[int, Doc('an int')]
    help_str = DCDoc1.make_parser().format_help()
    assert re.search(r'x\s+an int', help_str)
    @dataclass
    class DCDoc2(CLIDataclass):
        x: Annotated[int, Doc('an int')] = field(metadata={'help': 'help string'})
    help_str = DCDoc2.make_parser().format_help()
    assert not re.search(r'x\s+an int', help_str)
    assert re.search(r'x\s+help string', help_str)

def test_typevar() -> None:
    """Tests a field with a generic type variable."""
    @dataclass
    class DC1(CLIDataclass, Generic[T]):
        val: T
    @dataclass
    class DC2(CLIDataclass, Generic[T]):
        val: list[T]
    for cls in [DC1, DC2]:
        for args in [[], ['--val', '1']]:
            with pytest.raises((TypeError, ValueError), match='.*T is not callable'):
                _ = cls.from_cli_args(args)

def test_switch() -> None:
    """Tests the switch=True field setting."""
    @dataclass
    class DCFalse(CLIDataclass):
        flag: bool = field(default=False, metadata={'switch': True})
    assert DCFalse.from_cli_args([]) == DCFalse(flag=False)
    assert DCFalse.from_cli_args(['--flag']) == DCFalse(flag=True)
    assert DCFalse.from_cli_args(['--no-flag']) == DCFalse(flag=False)
    assert DCFalse.from_cli_args(['--no-flag', '--flag']) == DCFalse(flag=True)
    assert DCFalse.from_cli_args(['--flag', '--no-flag']) == DCFalse(flag=False)
    @dataclass
    class DCTrue(CLIDataclass):
        flag: bool = field(default=True, metadata={'switch': True})
    assert DCTrue.from_cli_args([]) == DCTrue(flag=True)
    assert DCTrue.from_cli_args(['--flag']) == DCTrue(flag=True)
    assert DCTrue.from_cli_args(['--no-flag']) == DCTrue(flag=False)
    assert DCTrue.from_cli_args(['--no-flag', '--flag']) == DCTrue(flag=True)
    assert DCTrue.from_cli_args(['--flag', '--no-flag']) == DCTrue(flag=False)
    with pytest.raises(ValueError, match="cannot use switch=True for field 'val' which is not a bool"):
        @dataclass
        class DCStr(CLIDataclass):
            val: str = field(metadata={'switch': True})
    # check that this does not error even though the field type is represented as a string
    @dataclass
    class DCStringizedBool(CLIDataclass):
        flag: 'bool' = field(default=False, metadata={'switch': True})
    with pytest.raises(ValueError, match="cannot use switch=True for field 'x' with 1-letter name"):
        @dataclass
        class DCSingleChar(CLIDataclass):
            x: bool = field(metadata={'switch': True})
    with pytest.raises(ValueError, match="cannot use switch=True for field 'x' which is not a bool"):
        @dataclass
        class DCSingleCharStr(CLIDataclass):
            x: str = field(metadata={'switch': True})
