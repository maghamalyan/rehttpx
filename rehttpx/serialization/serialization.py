from typing import Any, Type, TypeVar

ModelType = TypeVar("ModelType")


class DeserializationError(Exception):
    pass


class SerializationError(Exception):
    pass


def serialize(obj: Any) -> dict[str, Any]:
    """
    Serialize a dataclass, Pydantic model, or any JSON-serializable object to a JSON string.
    """
    # Try dataclass
    try:
        from dataclasses import asdict, is_dataclass

        if is_dataclass(obj):
            return asdict(obj)  # type: ignore
    except ImportError:
        pass

    # Try pydantic
    try:
        # Don't import if not available
        import pydantic

        if isinstance(obj, pydantic.BaseModel):
            return obj.model_dump(mode="json")
    except ImportError:
        pass

    # Fallback: try generic JSON serialization
    raise SerializationError("Unsupported model type: " + str(type(obj)))


def deserialize(data: dict[str, Any], model: Type[ModelType]) -> ModelType:
    """
    Deserialize a JSON string to a Python object. If `model` is provided, attempts to instantiate:
      - a dataclass (if model is a dataclass)
      - a Pydantic model (if model is a subclass of pydantic.BaseModel)
      - otherwise, returns a dict
    """
    if model is None:
        raise DeserializationError("No model provided")

    # Try dataclass
    try:
        from dataclasses import is_dataclass

        if is_dataclass(model):
            return model(**data)  # type: ignore
    except ImportError:
        pass

    # Try pydantic
    try:
        import pydantic

        if issubclass(model, pydantic.BaseModel):
            return model.model_validate(data)  # type: ignore
    except ImportError:
        pass

    raise DeserializationError("Unable to deserialize to " + str(model))
