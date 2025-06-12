from typing import Type


def get_full_class_name(cls: Type):
    return f"{cls.__module__}.{cls.__qualname__}"
