"""Flexible serialization and deserialization for HTTP request/response data.

This package provides intelligent serialization capabilities for converting
Python objects to and from JSON data in HTTP requests and responses. It
supports multiple serialization frameworks with automatic detection and
graceful fallbacks.

Key Features
------------
* **Multi-framework support** - Works with dataclasses, Pydantic models, and plain objects
* **Automatic detection** - Intelligently detects object types for appropriate serialization
* **Graceful fallbacks** - Handles missing dependencies without breaking functionality
* **Type-safe operations** - Maintains type information during serialization/deserialization
* **Comprehensive logging** - Structured logging for debugging and monitoring
* **Error handling** - Clear error messages for unsupported types and invalid data

Quick Start
-----------
Basic serialization with dataclasses::

    >>> from dataclasses import dataclass
    >>> from rehttpx.serialization import serialize, deserialize
    >>>
    >>> @dataclass
    ... class User:
    ...     name: str
    ...     age: int
    >>>
    >>> user = User(name="Alice", age=30)
    >>> data = serialize(user)
    >>> {'name': 'Alice', 'age': 30}
    >>>
    >>> restored = deserialize(data, User)
    >>> User(name='Alice', age=30)

Pydantic model support::

    >>> from pydantic import BaseModel
    >>> from rehttpx.serialization import serialize, deserialize
    >>>
    >>> class Product(BaseModel):
    ...     name: str
    ...     price: float
    ...     in_stock: bool = True
    >>>
    >>> product = Product(name="Laptop", price=999.99)
    >>> data = serialize(product)
    >>> {'name': 'Laptop', 'price': 999.99, 'in_stock': True}
    >>>
    >>> restored = deserialize(data, Product)
    >>> Product(name='Laptop', price=999.99, in_stock=True)

HTTP client integration::

    >>> from rehttpx import ReClient
    >>> from rehttpx.serialization import serialize
    >>>
    >>> async with ReClient() as client:
    ...     user_data = serialize(user)
    ...     response = await client.post(
    ...         "https://api.example.com/users",
    ...         json=user_data
    ...     )

Error handling::

    >>> from rehttpx.serialization import SerializationError, DeserializationError
    >>>
    >>> try:
    ...     serialize(complex_object)
    ... except SerializationError as e:
    ...     print(f"Cannot serialize: {e}")
    >>>
    >>> try:
    ...     deserialize(invalid_data, User)
    ... except DeserializationError as e:
    ...     print(f"Cannot deserialize: {e}")

Supported Types
---------------
The serialization system supports:

* **Dataclasses** - Standard Python dataclasses with automatic field detection
* **Pydantic models** - Full support for Pydantic v2 BaseModel with validation
* **Plain objects** - Basic JSON-serializable types (dict, list, str, int, etc.)

The system gracefully handles missing dependencies - if Pydantic is not
installed, dataclass serialization still works, and vice versa.

Components
----------
* :func:`serialize` - Convert Python objects to JSON-compatible dictionaries
* :func:`deserialize` - Convert JSON data back to typed Python objects
* :class:`SerializationError` - Exception for serialization failures
* :class:`DeserializationError` - Exception for deserialization failures
"""

from .serialization import (
    serialize,
    deserialize,
    SerializationError,
    DeserializationError,
)

__all__ = [
    "serialize",
    "deserialize",
    "SerializationError",
    "DeserializationError",
]
