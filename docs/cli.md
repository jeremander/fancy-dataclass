<!-- markdownlint-disable MD046 MD052 -->

`fancy_dataclass` makes it super-easy to create command-line programs.

The [`CLIDataclass`][fancy_dataclass.cli.CLIDataclass] mixin lets you automatically generate a command-line (CLI) parser from a dataclass using [`argparse`](https://docs.python.org/3/library/argparse.html). This can save a lot of boilerplate code which would be required to set up the parser manually.

[`CLIDataclass`][fancy_dataclass.cli.CLIDataclass] additionally provides a [`run`][fancy_dataclass.cli.CLIDataclass.run] method which you override to perform arbitrary program logic, given the parsed arguments. You can then call [`main`][fancy_dataclass.cli.CLIDataclass.main] on your custom dataclass to run an entire program end-to-end (parser construction, argument parsing, main program logic).

By default, `CLIDataclass` provides a "help" option so that a help menu is printed out when the user passes in `-h` or `--help` as an argument. The help string for each argument can be provided in the dataclass field metadata.

## Usage Example

Define a `CLIDataclass` instantiating a simple command-line calculator program.

```python
from dataclasses import dataclass, field
from typing import Literal

from fancy_dataclass import CLIDataclass


@dataclass
class Calculator(CLIDataclass):
    """A simple calculator program."""
    operation: Literal['add', 'sub', 'mul', 'div'] = field(metadata={
        'help': 'operation to perform'
    })
    num1: float = field(metadata={
        'help': 'first number'
    })
    num2: float = field(metadata={
        'help': 'second number'
    })
    round: bool = field(metadata={
        'help': 'round result to the nearest whole number'
    })

    def run(self) -> None:
        # implement core program logic
        if self.operation == 'add':
            result = self.num1 + self.num2
        elif self.operation == 'sub':
            result = self.num1 - self.num2
        elif self.operation == 'mul':
            result = self.num1 * self.num2
        elif self.operation == 'div':
            result = self.num1 / self.num2
        else:
            raise ValueError('invalid operation')
        print(round(result) if self.round else result)


if __name__ == '__main__':
    Calculator.main()
```

Saving the code above as `calculator.py`, you can run:

```text
python calculator.py --help
```

This prints out the help menu:

```text
usage: calculator.py [-h] [--round] {add,sub,mul,div} num1 num2

A simple calculator program.

positional arguments:
  {add,sub,mul,div}  operation to perform
  num1               first number
  num2               second number

options:
  -h, --help         show this help message and exit
  --round            round result to the nearest whole number
```

Run the program with a few different options:

```text
python calculator.py add 2 3
5.0

python calculator.py add 3 -4
-1.0

python calculator.py div 8 3
2.6666666666666665

python calculator.py div 8 3 --round
3
```

## Details

A subclass of [`CLIDataclass`][fancy_dataclass.cli.CLIDataclass] configures an `argparse.ArgumentParser` automatically based on its field metadata (name, type, and `metadata` contents). Some useful methods are:

- [`make_parser`][fancy_dataclass.cli.CLIDataclass.make_parser]: configure and return a new `ArgumentParser`.
- [`from_args`][fancy_dataclass.cli.CLIDataclass.from_args]: construct an instance of the class from a parsed `argparse.Namespace`.
- [`from_cli_args`][fancy_dataclass.cli.CLIDataclass.from_cli_args]: construct an instance of the class from a list of CLI argument strings.
    - This is particularly helpful for unit testing.
- [`main`][fancy_dataclass.cli.CLIDataclass.main]: parse CLI arguments, then execute main program logic in the `run` method.

Of these, you will typically only call `main` in practice.

Additionally there are some "hook" methods which are intended to be overridden by subclasses to customize behavior:

- [`configure_argument`][fancy_dataclass.cli.CLIDataclass.configure_argument]: add a specific argument to an `ArgumentParser`
- [`process_args`][fancy_dataclass.cli.CLIDataclass.process_args]: handle a parsed `argparse.Namespace` before `from_args` is called
- [`run`][fancy_dataclass.cli.CLIDataclass.run]: perform main program logic

### Main Logic

Override the `run` method to customize the main program logic. Since this is an instance method, it has access to `self`, which stores all of the CLI parameters as its dataclass fields.

A major advantage of `CLIDataclass` over regular `argparse` is that it adds *type-safety* by ensuring all of the relevant parameters to the program are available and of the correct type. To make sure of type correctness at runtime, you can combine the [`ValidatedDataclass`](validate.md) mixin with `CLIDataclass`.

The `main` method is a class method, called with no arguments, which performs the following sequence of actions:

| Method Name | Action |
| --- | --- |
| `make_parser` | Construct a new argument parser. |
| `configure_parser` / `configure_argument` | Configure the parser with appropriate arguments, based on the dataclass fields and their metadata. |
| [`ArgumentParser.parse_args`] | Parse command-line arguments. By default, this uses `sys.argv` which gets populated from the command-line at runtime. |
| `process_args` | Post-process the arguments. |
| `from_args` | Construct a dataclass instance from the parsed arguments. |
| `run` | Run the main body of the program, using the parsed arguments. |

!!! warning

    The default implementation of `run` will raise a `NotImplementedError`. If your `CLIDataclass` is meant to embody the main executable logic, be sure to implement it. But sometimes you may use `CLIDataclass` simply as a bundle of arguments to be nested inside another one (see [nested `CLIDataclass`](#nested-clidataclass)). In that case it is fine to leave it unimplemented, since `run` will never be called.

### Errors and Exit Codes

If the command-line arguments are invalid (for example, a missing required argument, a value that cannot be converted to the field's type, or a value outside the allowed `Literal` [choices](#restricting-choices)), `argparse` prints a usage message and exits with status 2.

Passing `-h` or `--help` prints the help menu and exits with status 0. Exceptions raised inside `run` are not caught by `main`, so they propagate as usual.

### Class and Field Settings

You may customize the behavior of a `CLIDataclass` subclass by passing keyword arguments upon inheritance (see [mixin class settings](mixin.md#class-settings)). See [`CLIDataclassSettings`][fancy_dataclass.cli.CLIDataclassSettings] for the full list of settings. For field-specific settings, see [`CLIDataclassFieldSettings`][fancy_dataclass.cli.CLIDataclassFieldSettings].

### Argument Styles

CLI arguments can be either *positional arguments* or *options*. Positional arguments are simply parsed in sequence after the name of the executable, while options are introduced with arguments preceded by hyphens, e.g. `-o` or `--output-file`. By default, all dataclass fields will be translated into either positional arguments or options. The basic rules are:

- If the field's type is `bool`, it becomes a *flag* option. This is an option whose presence indicates some flag should be set to `True`, and whose absence indicates it is `False`.
- Otherwise, if the field has a default value, it becomes an option.
- Otherwise, it becomes a positional argument.

This default behavior can be overridden by setting a list of `args` in the field metadata.

For options, the name of the argument will be as follows:

- If the field's name is one letter long, the argument is a single hyphen followed by the name.
- Otherwise, the argument is two hyphens followed by the name, with underscores converted to hyphens.

For example:

```python
@dataclass
class Example(CLIDataclass):
    input_file: str
    extra: int = field(metadata={'args': ['-e', '--extra']})
    flag: bool = False
    j: int = 1
    some_value: int = 123
```

Following the rules above:

- `input_file` becomes a positional argument.
- `extra` becomes an option which can be parsed as either `-e` or `--extra`.
    - Although it is an option, it is actually *required* since no default value is provided.
- `flag` becomes a boolean flag called `--flag`.
- `j` becomes an option called `-j`.
- `some_value` becomes an option called `--some-value` (note the underscore becomes a hyphen).

### Field Types

By default, strings from the command-line will be coerced to the dataclass field's type. For example, a field of type `int` will parse integer values and will [error](#errors-and-exit-codes) on other values.

To override the default type coercion behavior, set the `type` setting in the field metadata. `type` does not have to be a type; it can actually be a *function* which parses a value from a string. For example, setting `type` to `str.lower` would convert the argument string to lowercase.

In general, only simple data types are supported. More complex types like custom classes or union types will not work (except in the case of [subcommands](#subcommands). Some container types like `list[str]` are OK (see below).

#### Number of Arguments

Each field assumes a single argument value by default, but you can override this with the `nargs` field setting:

- An integer indicates exactly how many arguments to expect.
- `'*'` means any number of arguments.
- `'+'` means one or more arguments.

When using these options, it is recommended to set the field type to something like `list[str]` or `list[int]` in order to collect all of the arguments into a list. If you set the field to a list type and omit `nargs`, it will default to `'*'`.

Argument lists can be used for both positional and optional arguments.

#### Boolean Flags and Switches

The typical pattern for boolean flags is to set a field like `flag: bool = False`. The default behavior is equivalent to setting `action` to `'store_true'` in the field metadata, in which passing `--flag` (with no arguments) in the CLI will set the value of `flag` to `True`.

On the other hand, setting `switch` to `True` in the field metadata will recognize *two* arguments, `--flag` and `--no-flag`, which set the value of `flag` to `True` or `False`, respectively.

#### Restricting Choices

To restrict the set of valid values of an argument to an explicit set, you may annotate the dataclass field type with a [`typing.Literal`](https://docs.python.org/3/library/typing.html#typing.Literal) type listing the available choices.

This is equivalent to passing a list of `choices` in the field metadata, but `Literal` has the added advantage of supporting stricter static type checking, so that approach should be preferred as long as the choices are known up-front (not computed dynamically).

### Customization

You may want to further customize the behavior of specific arguments. The simplest way to do this is by passing additional field metadata. Most of the arguments supported by [`ArgumentParser.add_argument`](https://docs.python.org/3/library/argparse.html#argparse.ArgumentParser.add_argument) are supported. See [`CLIDataclassFieldSettings`][fancy_dataclass.cli.CLIDataclassFieldSettings] for the full list of settings.

A common case is when you want to *exclude* a field from being a CLI argument (using just a default value). To exclude a field, simply set `parse_exclude` to `True` in the field metadata.

In rare cases you may want to customize behavior beyond what the field settings can accomplish. To do so, you can override the [`configure_argument`][fancy_dataclass.cli.CLIDataclass.configure_argument] method to modify the `ArgumentParser` directly.

### Help Menu

You can customize both the top-level help menu text and the per-argument text.

For the top-level help text (the *description*), set either (1) the class docstring, or (2) the `help_descr` [class setting][fancy_dataclass.cli.CLIDataclassSettings], where the latter takes priority.

For per-argument help, set the `help` [field setting][fancy_dataclass.cli.CLIDataclassFieldSettings].

### Composing CLIs

#### Nested `CLIDataclass`

Sometimes it is convenient to bundle together some related arguments to reuse them more easily. You can *nest* a `CLIDataclass` as a field of another `CLIDataclass`, and the resulting argument parser will be roughly equivalent to including all of the fields of the nested class. For example:

```python
@dataclass
class FileArgs(CLIDataclass):
    input_file: str
    output_file: str

@dataclass
class MyCLI(CLIDataclass):
    file_args: FileArgs
    verbose: bool = False
```

This will expose `--input-file`, `--output-file`, and `--verbose` as CLI arguments (but *not* `--file-args`, since that behaves as just a container of arguments rather than its own argument).

This technique allows for more than one level of nesting, i.e. a nested `CLIDataclass` can have its own `CLIDataclass` fields as well.

An error will occur if there are field name collisions across nested `CLIDataclass` fields, or between a nested `CLIDataclass` and a top-level field.

#### Argument Groups

An *argument group* is a group of CLI arguments which appear together in the help menu. They can optionally have their own group description text. There are two ways to configure a group:

1. Set `group` to the same group name in the field metadata of all fields belonging to the group:

    ```python
    @dataclass
    class MyCLI(CLIDataclass):
        input_file: str = field(metadata={'group': 'file arguments'})
        output_file: str = field(metadata={'group': 'file arguments'})
        verbose: bool = False
    ```

2. Put all group fields into a nested `CLIDataclass`, then set the `group` field metadata once for that field.

    ```python
    @dataclass
    class FileArgs(CLIDataclass):
        """File-related arguments."""
        input_file: str
        output_file: str

    @dataclass
    class MyCLI(CLIDataclass):
        file_args: FileArgs = field(metadata={'group': 'file arguments'})
        verbose: bool = False
    ```

Method 2, while slightly more cumbersome, has the advantage that you can set the group description in the nested dataclass's docstring, and this will show up in the help menu just before the group arguments.

A (mutually) *exclusive group* is a special kind of group where only one of the arguments in the group is allowed to be used. Designating exclusive groups is nearly identical to regular groups, except you set the `exclusive_group` metadata instead of `group`. Both Methods 1 and 2 above for groups will work as well for exclusive groups.

Exclusive group fields must be options, not positional arguments, so be sure to include default values for all of them.

You cannot nest a group inside a group, an exclusive group inside an exclusive group, or a group inside an exclusive group. You *can* nest an exclusive group inside a group.

#### Subcommands

`CLIDataclass` supports *subcommands* using a nested field whose type is a union of `CLIDataclass` types, one for each subcommand. The field's metadata should mark it as a subcommand by setting `subcommand` to `True`. Below is an example.

```python
from dataclasses import dataclass, field

from fancy_dataclass.cli import CLIDataclass

@dataclass
class Hello(CLIDataclass):
    """Say hello."""
    user: str
    emphatic: bool = False

    def run(self) -> None:
        greeting = f'Hello, {self.user}!'
        if self.emphatic:
            greeting += '!!'
        print(greeting)

@dataclass
class Goodbye(CLIDataclass):
    """Say goodbye."""
    user: str

    def run(self) -> None:
        print(f'Goodbye, {self.user}.')

@dataclass
class GreetCLI(CLIDataclass):
    """Greet the user."""
    subcommand: Hello | Goodbye = field(metadata={'subcommand': True})


if __name__ == '__main__':
    GreetCLI.main()
```

Saving as `greet.py` then running `python greet.py --help` shows the help menu:

```text
usage: greet.py [-h] subcommand ...

Greet the user.

positional arguments:
  subcommand
    hello     say hello
    goodbye   say goodbye

options:
  -h, --help  show this help message and exit
```

Note that:

1. The subcommand names are derived automatically from the class names (lowercase, converted from camel case to kebab case). The default name can be overridden with the `command_name` [class setting][fancy_dataclass.cli.CLIDataclassSettings].
2. The subcommand docstrings get rendered in the help as lowercase with the final period removed. This can be overridden with the `help_descr_brief` class setting.

Running `python greet.py hello Alice --emphatic`:

```text
Hello, Alice!!!
```

Note that in this example, `GreetCLI` did not have to implement `run`. An implementation was generated automatically by delegating to each of the subcommands' own `run` methods.

A `CLIDataclass` object is instantiated after the arguments are parsed. This can be done explicitly via the [`from_args`][fancy_dataclass.cli.CLIDataclass.from_args] or [`from_cli_args`][fancy_dataclass.cli.CLIDataclass.from_cli_args] class methods. The type of the subcommand field will be chosen based on which subcommand was chosen. To obtain the name of the chosen subcommand, you can access the `subcommand_name` property.
