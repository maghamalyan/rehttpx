from typing import Any, Type, TypeVar

from rehttpx.logging import get_logger

ModelType = TypeVar("ModelType")

# module logger
logger = get_logger(__name__)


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
            result = asdict(obj)  # type: ignore
            logger.debug(
                "Serialized dataclass",
                extra={
                    "event": "serialize_dataclass",
                    "type": obj.__class__.__name__,
                },
            )
            return result
    except ImportError:
        pass

    # Try pydantic
    try:
        # Don't import if not available
        import pydantic

        if isinstance(obj, pydantic.BaseModel):
            result = obj.model_dump(mode="json")
            logger.debug(
                "Serialized pydantic model",
                extra={
                    "event": "serialize_pydantic",
                    "type": obj.__class__.__name__,
                },
            )
            return result
    except ImportError:
        pass

    # Fallback: try generic JSON serialization
    logger.error(
        "Unsupported model type for serialization",
        extra={
            "event": "serialize_error",
            "type": str(type(obj)),
        },
    )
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
            result = model(**data)
            logger.debug(
                "Deserialized to dataclass",
                extra={
                    "event": "deserialize_dataclass",
                    "type": model.__name__,
                },
            )
            return result  # type: ignore
    except ImportError:
        pass

    # Try pydantic
    try:
        import pydantic

        if issubclass(model, pydantic.BaseModel):
            result = model.model_validate(data)
            logger.debug(
                "Deserialized to pydantic model",
                extra={
                    "event": "deserialize_pydantic",
                    "type": model.__name__,
                },
            )
            return result  # type: ignore
    except ImportError:
        pass

    logger.error(
        "Unable to deserialize",
        extra={
            "event": "deserialize_error",
            "type": str(model),
        },
    )
    raise DeserializationError("Unable to deserialize to " + str(model))
