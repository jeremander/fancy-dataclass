from dataclasses import dataclass, field
from typing import ClassVar, Optional
import warnings

import pytest

from fancy_dataclass.mixin import DataclassMixin
from fancy_dataclass.settings import FieldSettings, MixinSettings, _DataclassMapping
from fancy_dataclass.utils import FieldTypeValidationError


@dataclass
class MySettingsOpt(MixinSettings):
    enhanced: bool = False

@dataclass
class MySettingsReq(MixinSettings):
    enhanced: bool

@dataclass
class MyFieldSettings(FieldSettings):
    flag: bool = False


class TestSettings:
    """Tests MixinSettings and FieldSettings."""

    def test_field_settings(self) -> None:
        """Tests the FieldSettings class."""
        fld_empty = field()
        fld_pos = field(metadata={'positive': True})
        fld_wrong_type = field(metadata={'positive': 1})
        class MyFieldSettings1(FieldSettings):
            pass
        with pytest.raises(TypeError, match='MyFieldSettings1 is not a dataclass'):
            _ = MyFieldSettings1.from_field(fld_pos)
        MyFieldSettings1 = dataclass(MyFieldSettings1)  # type: ignore[misc]
        # extra metadata is ignored
        assert MyFieldSettings1.from_field(fld_pos) == MyFieldSettings1()
        @dataclass
        class MyFieldSettings2(FieldSettings):
            positive: bool
        assert MyFieldSettings2.from_field(fld_pos) == MyFieldSettings2(True)
        with pytest.raises(TypeError, match="missing 1 required positional argument: 'positive'"):
            _ = MyFieldSettings2.from_field(fld_empty)
        with pytest.raises(
            TypeError,
            match="field 'positive' of .*MyFieldSettings2: value 1 does not match expected type bool",
        ):
            _ = MyFieldSettings2.from_field(fld_wrong_type)
        @dataclass
        class MyFieldSettings3(FieldSettings):
            positive: bool = False
        assert MyFieldSettings3.from_field(fld_pos) == MyFieldSettings3(True)
        assert MyFieldSettings3.from_field(fld_empty) == MyFieldSettings3(False)

    def test_invalid_settings_fields(self) -> None:
        """Tests field validation of MixinSettings and FieldSettings."""
        @dataclass
        class MyMixinSettings(MixinSettings):
            x: int
        @dataclass
        class MyFieldSettings(FieldSettings):
            x: int
        for cls in [MyMixinSettings, MyFieldSettings]:
            with pytest.raises(
                FieldTypeValidationError,
                match=f"field 'x' of .*{cls.__name__}: value '1' does not match expected type int",
            ):
                _ = cls('1')  # type: ignore[arg-type]


class TestDataclassMixin:
    """Tests the DataclassMixin class."""

    def test_post_dataclass_wrap_hook(self) -> None:
        """Tests the __post_dataclass_wrap__ hook."""
        class MyMixin(DataclassMixin):
            _my_value: int
            @classmethod
            def __post_dataclass_wrap__(cls) -> None:
                super().__post_dataclass_wrap__()
                cls._my_value = 123
        assert not hasattr(MyMixin, '_my_value')
        # method triggers when wrapped into a dataclass
        MyMixin2 = dataclass(MyMixin)
        assert MyMixin2 is MyMixin
        assert MyMixin2.__name__ == 'MyMixin'
        assert MyMixin2._my_value == 123

    def test_settings_valid(self) -> None:
        """Tests the settings instantiation mechanism of DataclassMixin."""
        class MyMixin(DataclassMixin):
            pass
        assert MyMixin.__settings_type__ is None
        assert MyMixin.__settings__ is None
        with pytest.raises(TypeError, match='could not get class settings'):
            _ = MyMixin._class_settings()
        class MyMixin(DataclassMixin):
            __settings_type__ = MySettingsOpt
        assert MyMixin.__settings_type__ is MySettingsOpt
        assert MyMixin.__settings__ is None
        assert MyMixin._class_settings() == MySettingsOpt(enhanced=False)
        # base class instantiates the default settings from the type
        @dataclass
        class MyDC(MyMixin):
            pass
        assert MyDC.__settings_type__ is None
        assert MyDC.__settings__ is None
        with pytest.raises(TypeError, match='could not get class settings'):
            _ = MyDC._class_settings()
        assert MyDC._class_settings(base=MyMixin) == MySettingsOpt(enhanced=False)
        # override default field with a kwarg
        @dataclass
        class MyDC(MyMixin, enhanced=True):
            pass
        assert MyDC.__settings_type__ is None
        assert MyDC.__settings__ is None
        with pytest.raises(TypeError, match='could not get class settings'):
            _ = MyDC._class_settings()
        assert MyDC._class_settings(base=MyMixin) == MySettingsOpt(enhanced=True)
        # settings propagate to subclasses
        @dataclass
        class MyDCSub(MyDC):
            pass
        assert MyDCSub.__settings_type__ is None
        assert MyDCSub.__settings__ is None
        with pytest.raises(TypeError, match='could not get class settings'):
            _ = MyDCSub._class_settings()
        with pytest.raises(TypeError, match='could not get class settings'):
            _ = MyDCSub._class_settings(base=MyDC)
        assert MyDCSub._class_settings(base=MyMixin) == MySettingsOpt(enhanced=True)
        # can set keyword argument on the base mixin class
        @dataclass
        class MyMixin(DataclassMixin, enhanced=False):
            __settings_type__ = MySettingsOpt
        assert MyMixin.__settings__ is None
        assert MyMixin._class_settings() == MySettingsOpt(enhanced=False)
        # test that subclass overrides settings
        @dataclass
        class MyDC(MyMixin, enhanced=True):
            pass
        assert MyDC.__settings__ is None
        with pytest.raises(TypeError, match='could not get class settings'):
            _ = MyDC._class_settings()
        assert MyDC._class_settings(base=MyMixin) == MySettingsOpt(enhanced=True)
        @dataclass
        class MyDC2(MyDC, enhanced=False):
            pass
        assert MyDC2.__settings__ is None
        with pytest.raises(TypeError, match='could not get class settings'):
            _ = MyDC2._class_settings()
        with pytest.raises(TypeError, match='could not get class settings'):
            _ = MyDC2._class_settings(base=MyDC)
        assert MyDC2._class_settings(base=MyMixin) == MySettingsOpt(enhanced=False)
        # valid settings
        @dataclass
        class MyDC(MyMixin):
            __settings_type__ = MySettingsOpt
            __settings__ = MySettingsOpt(enhanced=True)
        # __settings__ overrides the parent's kwarg
        assert MyDC._class_settings(base=MyMixin) == MySettingsOpt(enhanced=True)
        assert MyDC._class_settings(base=MyDC) == MySettingsOpt(enhanced=True)
        # subclasses do *not* inherit __settings__ from their parent
        class MySub(MyDC):
            pass
        assert MySub.__settings__ is None
        assert MySub._class_settings(base=MyMixin) == MySettingsOpt(enhanced=True)
        MyDCSub: type = dataclass(MySub)
        assert MyDCSub.__settings__ is None
        assert MyDCSub._class_settings(base=MyMixin) == MySettingsOpt(enhanced=True)
        # can set required keyword arg on the base class
        @dataclass
        class MyMixinReq(DataclassMixin, enhanced=False):
            __settings_type__ = MySettingsReq
        @dataclass
        class MyDC(MyMixinReq):
            pass
        assert MyDC.__settings__ is None
        with pytest.raises(TypeError, match='could not get class settings'):
            _ = MyDC._class_settings()
        assert MyDC._class_settings(base=MyMixinReq) == MySettingsReq(enhanced=False)
        # explicitly set __settings__ attribute of child class to None
        @dataclass
        class MyMixinReq(DataclassMixin):
            __settings_type__ = MySettingsReq
            __settings__ = MySettingsReq(enhanced=False)
        @dataclass
        class MyDC(MyMixinReq):
            __settings__ = None
        assert MyDC.__settings__ is None
        with pytest.raises(TypeError, match='could not get class settings'):
            _ = MyDC._class_settings()
        assert MyDC._class_settings(base=MyMixinReq) == MySettingsReq(enhanced=False)

    def test_settings_invalid(self) -> None:
        """Tests error conditions for DataclassMixin settings."""
        class MyMixin(DataclassMixin):
            pass
        with pytest.raises(TypeError, match=r'MyDC.__settings__ requires __settings_type__ to also be defined'):
            @dataclass
            class MyDC(MyMixin):
                __settings__ = MySettingsOpt()
        # pass unrecognized kwarg
        with pytest.raises(TypeError, match="unknown settings field 'enhanced' for MyDC1"):
            @dataclass
            class MyDC1(MyMixin, enhanced=True):
                pass
        class MyMixin(DataclassMixin):
            __settings_type__ = MySettingsOpt
        with pytest.raises(TypeError, match="unknown settings field 'fake' for MyDC2"):
            @dataclass
            class MyDC2(MyMixin, fake=True):
                pass
        # fail to pass required setting
        with pytest.raises(TypeError, match="missing 1 required positional argument: 'enhanced'"):
            @dataclass
            class MyMixin(DataclassMixin):
                __settings_type__ = MySettingsReq
        @dataclass
        class MyMixinReq(DataclassMixin):
            __settings_type__ = MySettingsReq
            __settings__ = MySettingsReq(enhanced=False)
        # set __settings__ attribute to invalid type
        with pytest.raises(TypeError, match=r'MyDC3\.__settings__ should be an instance of MySettingsReq'):
            @dataclass
            class MyDC3(MyMixin):
                __settings_type__ = MySettingsReq
                __settings__ = 1  # type: ignore[assignment]
        # set settings to a regular class
        class NonDCSettings:
            pass
        with pytest.raises(TypeError, match=r'MyDC4\.__settings_type__ should be a subclass of MixinSettings'):
            @dataclass
            class MyDC4(MyMixin):
                __settings_type__ = NonDCSettings  # type: ignore[assignment]
        # set settings to a non-dataclass subclass of MixinSettings
        class NonDCSettings(MixinSettings):
            pass
        with pytest.raises(TypeError, match='NonDCSettings is not a dataclass'):
            @dataclass
            class MyDC5(MyMixin):
                __settings_type__ = NonDCSettings  # type: ignore[assignment]
        # __settings__ attribute conflicts with inheritance kwargs
        with pytest.raises(TypeError, match="redundant specification of field 'enhanced' for MyDC6"):
            @dataclass
            class MyDC6(MyMixinReq, enhanced=False):
                __settings_type__ = MySettingsReq
                __settings__ = MySettingsReq(enhanced=True)

    def test_settings_kwargs_override(self) -> None:
        """Tests overriding settings via kwargs."""
        @dataclass
        class DCSettings(MixinSettings):
            a: bool = True
            b: bool = True
        @dataclass
        class DC1(DataclassMixin):
            __settings_type__ = DCSettings
            __settings__ = DCSettings()
        @dataclass
        class DC2(DC1, a=False):
            pass
        @dataclass
        class DC3(DC2, b=False):
            pass
        assert DC1.__settings_kwargs__ == {'a': True, 'b': True}
        assert DC1._class_settings(base=DC1) == DCSettings(a=True, b=True)
        assert DC2.__settings_kwargs__ == {'a': False, 'b': True}
        assert DC2._class_settings(base=DC1) == DCSettings(a=False, b=True)
        assert DC3.__settings_kwargs__ == {'a': False, 'b': False}
        assert DC3._class_settings(base=DC1) == DCSettings(a=False, b=False)

    def test_reconcile_class_settings(self) -> None:
        """Tests reconciliation of class settings when subclassing multiple DataclassMixins."""
        @dataclass
        class Settings1(MixinSettings):
            a: int = 1
        class Mixin1(DataclassMixin):
            __settings_type__: ClassVar[Optional[type[MixinSettings]]] = Settings1
        @dataclass
        class Settings2(MixinSettings):
            b: int = 2
            c: int = 3
        class Mixin2(DataclassMixin):
            __settings_type__: ClassVar[Optional[type[MixinSettings]]] = Settings2
        @dataclass
        class Settings3(MixinSettings):
            pass
        class Mixin3(DataclassMixin):
            __settings_type__: ClassVar[Optional[type[MixinSettings]]] = Settings3
        @dataclass
        class Settings4(MixinSettings):
            c: int = 4
            d: int = 5
        class Mixin4(DataclassMixin):
            __settings_type__: ClassVar[Optional[type[MixinSettings]]] = Settings4
        @dataclass
        class DC1(Mixin1):
            ...
        assert DC1.__settings_type__ is None
        assert DC1.__settings__ is None
        assert DC1._class_settings(base=Mixin1) == Settings1()
        @dataclass
        class DC2(Mixin1, Mixin2, Mixin3):
            ...
        assert DC2.__settings_type__ is None
        assert DC2.__settings__ is None
        assert DC2._class_settings(base=Mixin1) == Settings1()
        assert DC2._class_settings(base=Mixin2) == Settings2()
        assert DC2._class_settings(base=Mixin3) == Settings3()
        @dataclass
        class DC3(Mixin1, Mixin2, Mixin3):
            __settings_type__ = None
        assert DC3.__settings_type__ is None
        assert DC3.__settings__ is None
        assert DC3._class_settings(base=Mixin1) == Settings1()
        assert DC3._class_settings(base=Mixin2) == Settings2()
        assert DC3._class_settings(base=Mixin3) == Settings3()
        @dataclass
        class DC4(Mixin1, Mixin2, Mixin3):
            __settings_type__ = Settings2
        assert DC4.__settings_type__ is Settings2
        assert DC4.__settings__ is None
        assert DC4._class_settings(base=Mixin1) == Settings1()
        assert DC4._class_settings(base=Mixin2) == Settings2()
        assert DC4._class_settings(base=Mixin3) == Settings3()
        assert DC4._class_settings() == Settings2()
        @dataclass
        class DC5(Mixin1, Mixin2, Mixin3, a=100):
            ...
        assert DC5.__settings_type__ is None
        assert DC5.__settings__ is None
        assert DC5._class_settings(base=Mixin1) == Settings1(a=100)
        assert DC5._class_settings(base=Mixin2) == Settings2()
        assert DC5._class_settings(base=Mixin3) == Settings3()
        with pytest.raises(TypeError, match='could not get class settings'):
            _ = DC5._class_settings()
        @dataclass
        class DC6(Mixin1, Mixin2, Mixin3, a=100):
            __settings_type__ = Settings2
        assert DC6.__settings_type__ is Settings2
        assert DC6.__settings__ is None
        assert DC6._class_settings(base=Mixin1) == Settings1(a=100)
        assert DC6._class_settings(base=Mixin2) == Settings2()
        assert DC6._class_settings(base=Mixin3) == Settings3()
        assert DC6._class_settings() == Settings2()
        @dataclass
        class DC7(Mixin1, Mixin2, Mixin3, b=100):
            __settings_type__ = Settings2
        assert DC7.__settings_type__ is Settings2
        assert DC7.__settings__ is None
        assert DC7._class_settings(base=Mixin1) == Settings1()
        assert DC7._class_settings(base=Mixin2) == Settings2(b=100)
        assert DC7._class_settings(base=Mixin3) == Settings3()
        assert DC7._class_settings() == Settings2(b=100)
        # settings classes for bases have a conflicting field
        with pytest.raises(TypeError, match="error reconciling base class settings for DC8: duplicate field name 'c'"):
            @dataclass
            class DC8(Mixin2, Mixin4):
                ...
        # custom settings type with a conflicting field
        with pytest.raises(TypeError, match="error reconciling base class settings for DC9: duplicate field name 'c'"):
            @dataclass
            class DC9(Mixin2):
                __settings_type__ = Settings4

    def test_bases_with_conflicting_settings(self) -> None:
        """Tests inheritance from two mixins with the same settings type and conflicting settings."""
        @dataclass
        class Settings(MixinSettings):
            flag: bool
        @dataclass
        class DCBase1(DataclassMixin):
            __settings_type__ = Settings
            __settings__ = Settings(flag=False)
        @dataclass
        class DCBase2(DataclassMixin):
            __settings_type__ = Settings
            __settings__ = Settings(flag=True)
        @dataclass
        class DCSub1(DCBase1, DCBase2):
            ...
        assert DCSub1.__settings_type__ is None
        assert DCSub1.__settings__ is None
        assert DCSub1._class_settings(base=DCBase1) == Settings(flag=False)
        # NOTE: first base class's settings take priority
        assert DCSub1._class_settings(base=DCBase2) == Settings(flag=False)
        @dataclass
        class DCSub2(DCBase1, DCBase2, flag=True):
            ...
        assert DCSub2.__settings_type__ is None
        assert DCSub2.__settings__ is None
        assert DCSub2._class_settings(base=DCBase1) == Settings(flag=True)
        assert DCSub2._class_settings(base=DCBase2) == Settings(flag=True)

    def test_replace(self) -> None:
        """Tests the `_replace` method."""
        @dataclass
        class DC12(DataclassMixin):
            a: ClassVar[int] = 1
            b: int
        obj = DC12(1)
        assert obj._replace(b=2) == DC12(2)
        # no type-checking occurs
        assert obj._replace(b='b') == DC12('b')  # type: ignore[arg-type]
        # replace a non-field
        with pytest.raises(TypeError, match="'c' is not a valid field for DC12"):
            _ = obj._replace(c=3)
        # replace a ClassVar field
        with pytest.raises(TypeError, match="'a' is not a valid field for DC12"):
            _ = obj._replace(a=3)

    def test_field_settings_inheritance(self) -> None:
        """Tests the inheritance of field settings."""
        class MyMixin(DataclassMixin):
            __field_settings_type__ = MyFieldSettings
        assert MyMixin.__field_settings_type__ is MyFieldSettings
        assert not hasattr(MyMixin, '__field_settings_map__')
        with pytest.raises(TypeError, match='could not get field settings'):
            _ = MyMixin._field_settings('x', base=MyMixin)
        class NonDC(MyMixin):
            x: int
        assert NonDC.__field_settings_type__ is None
        assert not hasattr(NonDC, '__field_settings_map__')
        with pytest.raises(TypeError, match='could not get field settings'):
            _ = NonDC._field_settings('x', base=MyMixin)
        @dataclass
        class MyDC(MyMixin):
            x: int
        assert MyDC.__field_settings_type__ is None
        assert list(MyDC.__field_settings_map__) == [MyMixin]
        assert MyDC._field_settings('x', base=MyMixin) == MyFieldSettings(flag=False)
        with pytest.raises(TypeError, match='could not get field settings'):
            _ = MyDC._field_settings('x', base=MyDC)
        @dataclass
        class MyDC2(MyMixin):
            x: int = field(metadata={'flag': True})
        assert MyDC2.__field_settings_type__ is None
        assert list(MyDC.__field_settings_map__) == [MyMixin]
        assert MyDC2._field_settings('x', base=MyMixin) == MyFieldSettings(flag=True)
        with pytest.raises(ValueError, match="field 'y' does not exist for MyDC2"):
            _ = MyDC2._field_settings('y', base=MyMixin)
        with pytest.raises(TypeError, match='could not get field settings'):
            _ = MyDC2._field_settings('x', base=MyDC2)

    def test_wrap_dataclass(self) -> None:
        """Tests the wrap_dataclass function."""
        class NonDC:
            ...
        @dataclass
        class DC:
            x: int
        class MyMixin(DataclassMixin):
            __settings_type__ = MySettingsOpt
            __settings__ = MySettingsOpt()
            __field_settings_type__ = MyFieldSettings
        with pytest.raises(TypeError, match='NonDC is not a dataclass'):
            _ = MyMixin.wrap_dataclass(NonDC)
        DCWrapped = MyMixin.wrap_dataclass(DC)
        assert DCWrapped.__settings_type__ is None
        assert DCWrapped.__settings__ is None
        assert DCWrapped.__field_settings_type__ is None
        assert list(DCWrapped.__field_settings_map__) == [MyMixin]
        assert DCWrapped._class_settings(base=MyMixin) == MySettingsOpt()
        with pytest.raises(TypeError, match='could not get class settings for DC, base DC'):
            _ = DCWrapped._class_settings(base=DCWrapped)
        assert DCWrapped._field_settings('x', base=MyMixin) == MyFieldSettings()
        with pytest.raises(ValueError, match="field 'y' does not exist for DC"):
            _ = DCWrapped._field_settings('y', base=MyMixin)
        with pytest.raises(TypeError, match='could not get field settings for DC, base DC'):
            _ = DCWrapped._field_settings('x', base=DCWrapped)


class TestDataclassMapping:
    """Tests the _DataclassMapping class."""

    def test_basic(self) -> None:
        """Tests basic behavior of _DataclassMapping."""
        @dataclass
        class DC(_DataclassMapping):
            x: int
        obj = DC(1)
        assert len(obj) == 1
        assert list(obj) == ['x']
        assert obj['x'] == 1
        with pytest.raises(KeyError, match="'y'"):
            _ = obj['y']
        assert dict(obj) == {'x': 1}
        ctx = pytest.raises(TypeError, match="duplicate field 'x'")
        with ctx:
            _ = obj | obj
        d = {'x': 2}
        with ctx:
            _ = obj | d
        with ctx:
            _ = d | obj

    def test_non_dataclass(self) -> None:
        """Tests that errors occur if _DataclassMapping is used on a non-dataclass."""
        class DC(_DataclassMapping):
            x: int
        obj = DC()
        with pytest.raises(AttributeError, match='has no attribute'):
            _ = len(obj)
        with pytest.raises(AttributeError, match='has no attribute'):
            _ = list(obj)
        with pytest.raises(KeyError, match="'x'"):
            _ = obj['x']

    def test_combine_class_settings(self) -> None:
        """Tests the behavior of combining class settings in DataclassMixin inheritance."""
        @dataclass
        class Settings1(MixinSettings):
            x: int = 1
        @dataclass
        class Settings2(MixinSettings):
            y: int = 2
        @dataclass
        class Settings3(MixinSettings):
            x: int = 3
            z: int = 3
        @dataclass
        class DC1(DataclassMixin):
            __settings_type__: ClassVar[Optional[type[MixinSettings]]] = Settings1
            __settings__: ClassVar[Optional[MixinSettings]] = Settings1()
        @dataclass
        class DC2(DataclassMixin):
            __settings_type__: ClassVar[Optional[type[MixinSettings]]] = Settings2
            __settings__: ClassVar[Optional[MixinSettings]] = Settings2()
        @dataclass
        class DC3(DataclassMixin):
            __settings_type__: ClassVar[Optional[type[MixinSettings]]] = Settings3
            __settings__: ClassVar[Optional[MixinSettings]] = Settings3()
        # valid combination: fields are disjoint
        @dataclass
        class Sub12(DC1, DC2, **(Settings1(x=10) | Settings2(y=20))):
            ...
        assert Sub12._class_settings(base=DC1) == Settings1(x=10)
        assert Sub12._class_settings(base=DC2) == Settings2(y=20)
        with pytest.raises(TypeError, match='could not get class settings for Sub12, base DC3'):
            _ = Sub12._class_settings(base=DC3)
        # invalid combination: duplicate field
        with pytest.raises(TypeError, match="duplicate field 'x'"):
            @dataclass
            class Sub13Duplicate1(DC1, DC3, **(Settings1(x=10) | Settings3(x=30, z=30))):
                ...
        # same as above, but different style of merging kwargs
        with pytest.raises(TypeError, match="got multiple values for keyword argument 'x'"):
            @dataclass
            class Sub13Duplicate2(DC1, DC3, **Settings1(x=10), **Settings3(x=30, z=30)):
                ...

    def test_combine_field_settings(self) -> None:
        """Tests the behavior of combining field settings in DataclassMixin inheritance."""
        @dataclass
        class Settings1(FieldSettings):
            x: int = 1
        @dataclass
        class Settings2(FieldSettings):
            y: int = 2
        @dataclass
        class Settings3(FieldSettings):
            x: int = 3
            z: int = 3
        @dataclass
        class DC1(DataclassMixin):
            __field_settings_type__: ClassVar[Optional[type[FieldSettings]]] = Settings1
        @dataclass
        class DC2(DataclassMixin):
            __field_settings_type__: ClassVar[Optional[type[FieldSettings]]] = Settings2
        @dataclass
        class DC3(DataclassMixin):
            __field_settings_type__: ClassVar[Optional[type[FieldSettings]]] = Settings3
        # valid metadata: fields are disjoint
        @dataclass
        class Sub12(DC1, DC2):
            val: int = field(metadata=Settings1(x=10) | Settings2(y=20))
        assert Sub12._field_settings('val', base=DC1) == Settings1(x=10)
        assert Sub12._field_settings('val', base=DC2) == Settings2(y=20)
        with pytest.raises(TypeError, match='could not get field settings for Sub12, base DC3'):
            _ = Sub12._field_settings('val', base=DC3)
        # extraneous metadata keys are OK
        @dataclass
        class Sub12Extra(DC1, DC2):
            val: int = field(metadata=Settings1(x=10) | Settings2(y=20) | {'z': 30})
        assert Sub12Extra._field_settings('val', base=DC1) == Settings1(x=10)
        assert Sub12Extra._field_settings('val', base=DC2) == Settings2(y=20)
        # invalid metadata: duplicate key
        with pytest.raises(ValueError, match="duplicate key 'x'"):
            @dataclass
            class Sub12Duplicate1(DC1, DC2):
                val: int = field(metadata=Settings1(x=10) | Settings2(y=20) | {'x': 30})
        with pytest.raises(ValueError, match="duplicate key 'x'"):
            @dataclass
            class Sub12Duplicate2(DC1, DC2):
                val: int = field(metadata=Settings1(x=10) | Settings2(y=20) | Settings3(x=30, z=30))
        # classes can combine OK despite duplicate field settings keys, but it does issue a warning
        with pytest.warns(UserWarning, match="duplicate field settings for class 'Sub13': x"):
            @dataclass
            class Sub13(DC1, DC3):
                val: int
        assert Sub13._field_settings('val', base=DC1) == Settings1()
        assert Sub13._field_settings('val', base=DC3) == Settings3()
        with pytest.warns(UserWarning, match="duplicate field settings for class 'Sub13Duplicate1': x"):
            @dataclass
            class Sub13Duplicate1(DC1, DC3):
                val: int = field(metadata={'x': 100})
        assert Sub13Duplicate1._field_settings('val', base=DC1) == Settings1(x=100)
        assert Sub13Duplicate1._field_settings('val', base=DC3) == Settings3(x=100, z=3)
        with pytest.raises(TypeError, match="duplicate field 'x'"):
            @dataclass
            class Sub13Duplicate2(DC1, DC3):
                val: int = field(metadata=Settings1(x=10) | Settings3(x=30, z=30))
        # same as above, but different style of merging kwargs (dict conversion causes silent override instead of error)
        with pytest.warns(UserWarning, match="duplicate field settings for class 'Sub13Duplicate3': x"):
            @dataclass
            class Sub13Duplicate3(DC1, DC3):
                val: int = field(metadata={**Settings1(x=10), **Settings3(x=30, z=30)})
        assert Sub13Duplicate3._field_settings('val', base=DC1) == Settings1(x=30)
        # no warning if distinct base classes have the same FieldSettings type
        @dataclass
        class DC1Duplicate(DataclassMixin):
            __field_settings_type__: ClassVar[Optional[type[FieldSettings]]] = Settings1
        with warnings.catch_warnings():
            warnings.simplefilter('error')  # error if there is a warning
            @dataclass
            class Sub1Duplicate(DC1, DC1Duplicate):
                val: int = field(metadata=Settings1(x=10))
            assert Sub1Duplicate._field_settings('val', base=DC1) == Settings1(x=10)
            assert Sub1Duplicate._field_settings('val', base=DC1Duplicate) == Settings1(x=10)
