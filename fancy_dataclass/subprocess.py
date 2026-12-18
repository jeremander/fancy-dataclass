from collections.abc import Sequence
from dataclasses import dataclass
import subprocess
from typing import Any, ClassVar, Optional, cast

from typing_extensions import override

from fancy_dataclass.mixin import DataclassMixin
from fancy_dataclass.settings import FieldSettings, MixinSettings
from fancy_dataclass.utils import (
    TypeLike,
    _dataclass_field_type_cached,
    get_dataclass_fields,
    obj_class_name,
    type_is_classvar,
)


############
# SETTINGS #
############

@dataclass(frozen=True, kw_only=True)
class SubprocessDataclassSettings(MixinSettings):
    """Class-level settings for the [`SubprocessDataclass`][fancy_dataclass.subprocess.SubprocessDataclass] mixin.

    Subclasses of `SubprocessDataclass` may set the following fields as keyword arguments during inheritance:

    - `subproc_exec_name`: name of command-line executable to call
    - `subproc_extra_args`: list of additional arguments to pass after all of the field-derived arguments"""

    subproc_exec_name: Optional[str] = None
    subproc_extra_args: Optional[Sequence[str]] = None


@dataclass(frozen=True, kw_only=True)
class SubprocessDataclassFieldSettings(FieldSettings):
    """Settings for [`SubprocessDataclass`][fancy_dataclass.subprocess.SubprocessDataclass] fields.

    Each field may define a `metadata` dict containing any of the following entries:

    - `subproc_is_exec`: if `True`, use this field as the name of the executable, rather than an argument
    - `subproc_option_name`: command-line option name for this field
        - If a string, use this as the option name, prepending with one or two dashes if not provided
        - If `None`, use the field name prefixed by one dash (if single letter) or two dashes, with underscores
        replaced by dashes
        - If the field type is `bool`, will provide the argument as a flag if the value is `True`, and omit it otherwise
    - `subproc_exclude`:
        - If `True`, exclude this field in the subprocess args
        - If `False`, include this field in the subprocess args
        - If `None` (default), exclude this field in the subprocess args if the field is a `ClassVar`
    - `subproc_positional`: if `True`, make this a positional argument rather than an option
    - `subproc_flag`: if `False` and the field type is `bool`, treat the field as a regular option rather than a flag
    - `subproc_repeat`: if `True` and the field type is a list or tuple, repeat the option name for each sequence
        value
        - Examples:
            - If `False` (default), generate `--my-option value1 value2 value3`
            - If `True`, generate `--my-option value1 --my-option value2 --my-option value3`"""

    subproc_is_exec: bool = False
    subproc_option_name: Optional[str] = None
    subproc_exclude: Optional[bool] = None
    subproc_positional: bool = False
    subproc_flag: Optional[bool] = None
    subproc_repeat: Optional[bool] = None

    def __post_init__(self) -> None:
        # do some consistency checking of the settings
        if self.subproc_option_name == '':
            raise ValueError('empty string not allowed for subproc_option_name')
        if self.subproc_positional:
            if self.subproc_option_name:
                raise ValueError('cannot specify subproc_option_name when subproc_positional=True')
            if self.subproc_repeat:
                raise ValueError('cannot set both subproc_repeat=True and subproc_positional=True')

    def _should_exclude_field(self, field_type: TypeLike) -> bool:
        if type_is_classvar(field_type):
            # by default, exclude fields associated with the class rather than the instance
            return self.subproc_exclude is not False
        return self.subproc_exclude is True

    def _get_option_name(self, name: str) -> Optional[str]:
        """Given the name of a field, gets the name of the corresponding option for a subprocess command."""
        # determine the option name (if any)
        if self.subproc_positional:
            assert self.subproc_option_name is None  # guaranteed by earlier validation
            return None
        if self.subproc_option_name is None:
            # by default use the field name with underscore replaced by dash
            option_name = name.replace('_', '-')
        else:
            option_name = self.subproc_option_name
        if not option_name.startswith('-'):
            # assume a single dash if the name is a single letter, otherwise a double dash
            prefix = '-' if (len(option_name) == 1) else '--'
            option_name = prefix + option_name
        return option_name

    def _get_args_for_bool(self, val: bool) -> Optional[list[str]]:
        if self.subproc_flag is False:  # a literal boolean-valued option
            return [str(val)]
        if val:  # a boolean flag (no arguments)
            return []
        # otherwise, a flag will be absent (signal this by returning None)
        return None

    def _get_args_for_sequence(
        self,
        option_name: Optional[str],
        val: Sequence[Any],
    ) -> tuple[Optional[str], list[str]]:
        if self.subproc_repeat:  # repeat the argument for each value in the list
            assert not self.subproc_positional
            assert option_name
            args = [y for x in val for y in [option_name, str(x)]]
            return (None, args)
        # put the arguments in a sequence after the option
        args = [str(x) for x in val]
        return (option_name, args)


##########
# MIXINS #
##########

class SubprocessDataclass(DataclassMixin):
    """Mixin class providing a means of converting dataclass fields to command-line arguments that can be used to make a
    [subprocess](https://docs.python.org/3/library/subprocess.html) call.

    A subclass may configure settings by using
    [`SubprocessDataclassSettings`][fancy_dataclass.subprocess.SubprocessDataclassSettings] fields as keyword arguments
    when inheriting from `SubprocessDataclass`.

    Per-field settings can be passed into the `metadata` argument of each dataclass field.
    See [`SubprocessDataclassFieldSettings`][fancy_dataclass.subprocess.SubprocessDataclassFieldSettings] for the
    full list of settings."""

    __settings_type__ = SubprocessDataclassSettings
    __settings__: ClassVar[SubprocessDataclassSettings] = SubprocessDataclassSettings()
    __field_settings_type__ = SubprocessDataclassFieldSettings

    @classmethod
    def _subprocess_dataclass_settings(cls) -> SubprocessDataclassSettings:
        return cast(SubprocessDataclassSettings, cls._class_settings(base=SubprocessDataclass))

    @classmethod
    def _subprocess_dataclass_field_settings(cls, name: str) -> SubprocessDataclassFieldSettings:
        return cast(SubprocessDataclassFieldSettings, cls._field_settings(name, base=SubprocessDataclass))

    @classmethod
    @override
    def __post_dataclass_wrap__(cls) -> None:
        super().__post_dataclass_wrap__()
        cls_exec_name = cls._subprocess_dataclass_settings().subproc_exec_name
        # make sure there is at most one exec field
        exec_field = None
        for fld in get_dataclass_fields(cls, include_all=True):
            name = fld.name
            fld_settings = cls._subprocess_dataclass_field_settings(name)
            if fld_settings.subproc_is_exec:
                if cls_exec_name is not None:
                    raise TypeError(
                        "cannot set field's 'subproc_is_exec' flag to True (class already set executable to "
                        f"{cls_exec_name})"
                    )
                if exec_field is not None:
                    raise TypeError(
                        "cannot have more than one field with 'subproc_is_exec' flag set to True "
                        f"(already set executable to {exec_field})"
                    )
                exec_field = name
            if fld_settings.subproc_flag and (_dataclass_field_type_cached(cls, name) is not bool):  # type: ignore[arg-type]
                raise ValueError('cannot use subproc_flag=True when the field type is not bool')

    def get_arg(self, name: str) -> list[str]:
        """Gets the command-line arguments for the given dataclass field.

        Args:
            name: Name of dataclass field

        Returns:
            List of command-line args corresponding to the field"""
        settings = self._subprocess_dataclass_field_settings(name)
        if settings.subproc_is_exec:  # this field is the executable, so return no arguments
            return []
        tp = _dataclass_field_type_cached(type(self), name)  # type: ignore[arg-type]
        exclude = settings._should_exclude_field(tp)
        if exclude:  # exclude the argument
            return []
        val = getattr(self, name, None)
        if val is None:  # optional value is None
            return []
        if isinstance(val, SubprocessDataclass):  # get args via nested SubprocessDataclass
            if val.get_executable():  # nested value has an executable, so include it (e.g. a subcommand)
                return val.get_args()
            # otherwise, only include the arguments
            return val._get_args()
        # determine the option name (if any)
        option_name = settings._get_option_name(name)
        # determine the value
        if isinstance(val, bool):
            if (val := settings._get_args_for_bool(val)) is None:
                # value is false, so omit the flag
                return []
        elif isinstance(val, (list, tuple)):
            (option_name, val) = settings._get_args_for_sequence(option_name, val)
            if not val:  # empty sequence
                return []
        else:
            assert val is not None
            val = str(val)
        args = [option_name] if option_name else []
        args += val if isinstance(val, list) else [val]
        return args

    def get_executable(self) -> Optional[str]:
        """Gets the name of an executable to run with the appropriate arguments.

        By default, this obtains the name of the executable as follows:

        1. If the class settings specify a `subproc_exec_name` member, uses that.
        2. Otherwise, returns the value of the first dataclass field whose `subproc_is_exec` metadata flag is set to
        `True` (only one is permitted), and `None` otherwise.

        Returns:
            Name of the executable to run

        Raises:
            ValueError: If the executable is not a string"""
        def _check_type(val: Any) -> str:
            if isinstance(val, str):
                return val
            raise ValueError(f'executable is {val} (must be a string)')
        cls_settings = self._subprocess_dataclass_settings()
        if cls_settings.subproc_exec_name:
            return _check_type(cls_settings.subproc_exec_name)
        for fld in get_dataclass_fields(self, include_all=True):
            fld_settings = self._subprocess_dataclass_field_settings(fld.name)
            if fld_settings.subproc_is_exec:
                return _check_type(getattr(self, fld.name, None))
        return None

    def _get_args(self) -> list[str]:
        """Converts dataclass fields to a list of command-line arguments for a subprocess call.

        This excludes the executable name itself."""
        args = []
        for fld in get_dataclass_fields(self, include_all=True):
            args += [arg for arg in self.get_arg(fld.name) if arg]
        args += list(self._subprocess_dataclass_settings().subproc_extra_args or [])
        return args

    def get_args(self) -> list[str]:
        """Converts dataclass fields to a list of command-line arguments for a subprocess call.

        This includes the executable name itself as the first argument, if there is one.

        Returns:
            List of command-line args corresponding to the dataclass fields"""
        args = self._get_args()
        if (executable := self.get_executable()):
            args = [executable] + args
        return args

    def run_subprocess(self, **kwargs: Any) -> subprocess.CompletedProcess[Any]:
        """Executes the full subprocess command corresponding to the dataclass parameters.

        Args:
            kwargs: Keyword arguments passed to `subprocess.run`

        Returns:
            `CompletedProcess` object produced by `subprocess.run`

        Raises:
            ValueError: If no executable was found from the `get_executable` method"""
        executable = self.get_executable()
        if not executable:
            raise ValueError(f'no executable identified for use with {obj_class_name(self)} instance')
        return subprocess.run(self.get_args(), **kwargs)  # noqa: PLW1510
