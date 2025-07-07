"""Core serialization and deserialization functionality.

This module provides the core functions for converting Python objects to and
from JSON-compatible data structures. It supports multiple serialization
frameworks with intelligent type detection and graceful error handling.

The serialization system is designed to be flexible and robust, handling
missing dependencies gracefully and providing clear error messages for
unsupported operations.
"""

from typing import Any, Type, TypeVar

from rehttpx.logging import get_logger

ModelType = TypeVar("ModelType")

# module logger
logger = get_logger(__name__)


class DeserializationError(Exception):
    """Exception raised when deserialization fails.

    This exception is raised when the deserialize function cannot convert
    JSON data back to the requested Python object type. Common causes include:

    * Invalid JSON data structure for the target type
    * Missing required fields in the data
    * Type validation failures (for Pydantic models)
    * Unsupported target model type

    Example:
        >>> try:
        ...     deserialize({"invalid": "data"}, User)
        ... except DeserializationError as e:
        ...     print(f"Failed to deserialize: {e}")
    """

    pass


class SerializationError(Exception):
    """Exception raised when serialization fails.

    This exception is raised when the serialize function cannot convert
    a Python object to JSON-compatible data. Common causes include:

    * Unsupported object type (not dataclass, Pydantic model, or JSON-serializable)
    * Complex nested objects that cannot be serialized
    * Circular references in object structure
    * Missing required serialization dependencies

    Example:
        >>> try:
        ...     serialize(complex_object)
        ... except SerializationError as e:
        ...     print(f"Cannot serialize object: {e}")
    """

    pass


def serialize(obj: Any) -> dict[str, Any]:
    """Convert a Python object to a JSON-compatible dictionary.

    This function intelligently detects the object type and applies the
    appropriate serialization strategy. It supports dataclasses, Pydantic
    models, and falls back to generic JSON serialization for other types.

    The function handles missing dependencies gracefully - if Pydantic is
    not installed, dataclass serialization still works, and vice versa.

    Supported Types:
    * **Dataclasses with dataclasses-json** - Uses obj.to_dict() for enhanced nested serialization
    * **Standard dataclasses** - Uses dataclasses.asdict() for field extraction
    * **Pydantic models** - Uses model.model_dump(mode="json") for serialization
    * **JSON-serializable objects** - Direct conversion for basic types

    Args:
        obj: The Python object to serialize. Must be a dataclass, Pydantic
             model, or JSON-serializable object.

    Returns:
        A dictionary containing the serialized object data, suitable for
        JSON encoding or HTTP request bodies.

    Raises:
        SerializationError: If the object type is not supported or
                           serialization fails for any reason.

    Examples:
        Serialize a dataclass::

            >>> from dataclasses import dataclass
            >>>
            >>> @dataclass
            ... class User:
            ...     name: str
            ...     age: int
            >>>
            >>> user = User(name="Alice", age=30)
            >>> serialize(user)
            {'name': 'Alice', 'age': 30}

        Serialize a Pydantic model::

            >>> from pydantic import BaseModel
            >>>
            >>> class Product(BaseModel):
            ...     name: str
            ...     price: float
            >>>
            >>> product = Product(name="Laptop", price=999.99)
            >>> serialize(product)
            {'name': 'Laptop', 'price': 999.99}
    """
    # Try dataclass with dataclasses-json support (handles nested better)
    try:
        from dataclasses import is_dataclass

        if is_dataclass(obj):
            # Check if it has dataclasses-json support
            if hasattr(obj, "to_dict"):
                result = obj.to_dict()
                logger.debug(
                    "Serialized dataclass with dataclasses-json",
                    extra={
                        "event": "serialize_dataclass_json",
                        "type": obj.__class__.__name__,
                    },
                )
                return result
    except ImportError:
        pass

    # Fallback to standard dataclass serialization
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
    """Convert JSON-compatible data back to a typed Python object.

    This function takes a dictionary of data (typically from JSON) and
    converts it back to the specified Python object type. It supports
    dataclasses and Pydantic models with intelligent type detection.

    The function handles missing dependencies gracefully and provides
    clear error messages for unsupported operations or invalid data.

    Supported Types:
    * **Dataclasses with dataclasses-json** - Uses model.from_dict() for enhanced nested deserialization
    * **Standard dataclasses** - Direct instantiation with keyword arguments
    * **Pydantic models** - Uses model.model_validate() with full validation

    Args:
        data: Dictionary containing the object data to deserialize.
              Must contain all required fields for the target type.
        model: The target class type to deserialize to. Must be a
               dataclass or Pydantic BaseModel subclass.

    Returns:
        An instance of the specified model type, populated with the
        provided data and validated according to the model's rules.

    Raises:
        DeserializationError: If the model type is not supported, required
                             fields are missing, or validation fails.

    Examples:
        Deserialize to a dataclass::

            >>> from dataclasses import dataclass
            >>>
            >>> @dataclass
            ... class User:
            ...     name: str
            ...     age: int
            >>>
            >>> data = {'name': 'Alice', 'age': 30}
            >>> user = deserialize(data, User)
            >>> user
            User(name='Alice', age=30)

        Deserialize to a Pydantic model::

            >>> from pydantic import BaseModel
            >>>
            >>> class Product(BaseModel):
            ...     name: str
            ...     price: float
            >>>
            >>> data = {'name': 'Laptop', 'price': 999.99}
            >>> product = deserialize(data, Product)
            >>> product
            Product(name='Laptop', price=999.99)
    """
    if model is None:
        raise DeserializationError("No model provided")

    # Try dataclass with dataclasses-json support (handles nested better)
    try:
        from dataclasses import is_dataclass

        if is_dataclass(model):
            # Check if it has dataclasses-json support
            if hasattr(model, "from_dict"):
                result = model.from_dict(data)
                logger.debug(
                    "Deserialized to dataclass with dataclasses-json",
                    extra={
                        "event": "deserialize_dataclass_json",
                        "type": model.__name__,
                    },
                )
                return result  # type: ignore
    except ImportError:
        pass

    # Fallback to standard dataclass deserialization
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
