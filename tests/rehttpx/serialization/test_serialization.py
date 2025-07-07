"""Comprehensive tests for serialization functionality."""

import pytest
from dataclasses import dataclass
from typing import Optional, Dict, Any

from rehttpx.serialization import (
    serialize,
    deserialize,
    SerializationError,
    DeserializationError,
)


# Test fixtures and helper classes
@dataclass
class SimpleUser:
    """Simple dataclass for testing."""

    name: str
    age: int


@dataclass
class ComplexUser:
    """Complex dataclass with optional fields and defaults."""

    name: str
    age: int
    email: Optional[str] = None
    active: bool = True
    metadata: Optional[Dict[str, Any]] = None


@dataclass
class NestedUser:
    """Dataclass with nested objects."""

    name: str
    profile: SimpleUser


# Test dataclasses-json enhanced classes
try:
    from dataclasses_json import dataclass_json

    @dataclass_json
    @dataclass
    class JsonEnabledUser:
        """Dataclass with dataclasses-json support."""

        name: str
        age: int

    @dataclass_json
    @dataclass
    class JsonEnabledProfile:
        """Complex dataclass with dataclasses-json support."""

        name: str
        age: int
        email: str = "default@example.com"

    @dataclass_json
    @dataclass
    class JsonEnabledNestedUser:
        """Nested dataclass with dataclasses-json support."""

        name: str
        profile: JsonEnabledProfile

    DATACLASSES_JSON_AVAILABLE = True
except ImportError:
    DATACLASSES_JSON_AVAILABLE = False


# Test classes for non-supported types
class PlainClass:
    def __init__(self, name: str):
        self.name = name


class TestSerializeDataclasses:
    """Test serialization of dataclass objects."""

    def test_serialize_simple_dataclass(self):
        """Test serializing a simple dataclass."""
        user = SimpleUser(name="Alice", age=30)
        result = serialize(user)

        assert result == {"name": "Alice", "age": 30}
        assert isinstance(result, dict)

    def test_serialize_complex_dataclass_with_defaults(self):
        """Test serializing dataclass with optional fields and defaults."""
        user = ComplexUser(name="Bob", age=25)
        result = serialize(user)

        expected = {
            "name": "Bob",
            "age": 25,
            "email": None,
            "active": True,
            "metadata": None,
        }
        assert result == expected

    def test_serialize_complex_dataclass_with_values(self):
        """Test serializing dataclass with all fields populated."""
        metadata = {"role": "admin", "department": "IT"}
        user = ComplexUser(
            name="Charlie",
            age=35,
            email="charlie@example.com",
            active=False,
            metadata=metadata,
        )
        result = serialize(user)

        expected = {
            "name": "Charlie",
            "age": 35,
            "email": "charlie@example.com",
            "active": False,
            "metadata": {"role": "admin", "department": "IT"},
        }
        assert result == expected

    def test_serialize_nested_dataclass(self):
        """Test serializing dataclass with nested dataclass fields."""
        profile = SimpleUser(name="Profile User", age=28)
        user = NestedUser(name="Main User", profile=profile)
        result = serialize(user)

        expected = {"name": "Main User", "profile": {"name": "Profile User", "age": 28}}
        assert result == expected

    def test_serialize_dataclass_with_none_values(self):
        """Test serializing dataclass with None values."""
        user = ComplexUser(name="None User", age=0, email=None, active=False)
        result = serialize(user)

        assert result["email"] is None
        assert result["active"] is False
        assert result["metadata"] is None

    def test_serialize_dataclass_with_empty_collections(self):
        """Test serializing dataclass with empty collections."""
        user = ComplexUser(
            name="Empty",
            age=20,
            metadata={},  # Empty dict
        )
        result = serialize(user)

        assert result["metadata"] == {}


class TestSerializePydanticModels:
    """Test serialization of Pydantic models (when available)."""

    def test_serialize_pydantic_model_when_available(self):
        """Test serializing Pydantic model when pydantic is available."""
        try:
            from pydantic import BaseModel

            class PydanticUser(BaseModel):
                name: str
                age: int

            user = PydanticUser(name="Pydantic User", age=25)
            result = serialize(user)

            assert result == {"name": "Pydantic User", "age": 25}
            assert isinstance(result, dict)

        except ImportError:
            pytest.skip("Pydantic not available")

    def test_serialize_falls_back_to_dataclass_when_pydantic_unavailable(self):
        """Test that serialization works with dataclasses even if pydantic is not used."""
        user = SimpleUser(name="Fallback User", age=30)
        result = serialize(user)

        # Should work with dataclass regardless of pydantic availability
        assert result == {"name": "Fallback User", "age": 30}


class TestSerializeDataclassesJson:
    """Test serialization with dataclasses-json support."""

    def test_serialize_dataclasses_json_when_available(self):
        """Test serializing dataclass with dataclasses-json when available."""
        if not DATACLASSES_JSON_AVAILABLE:
            pytest.skip("dataclasses-json not available")

        user = JsonEnabledUser(name="JSON User", age=25)
        result = serialize(user)

        assert result == {"name": "JSON User", "age": 25}
        assert isinstance(result, dict)

    def test_serialize_nested_dataclasses_json(self):
        """Test serializing nested dataclasses with dataclasses-json."""
        if not DATACLASSES_JSON_AVAILABLE:
            pytest.skip("dataclasses-json not available")

        profile = JsonEnabledProfile(
            name="Profile User", age=30, email="profile@example.com"
        )
        user = JsonEnabledNestedUser(name="Main User", profile=profile)
        result = serialize(user)

        expected = {
            "name": "Main User",
            "profile": {
                "name": "Profile User",
                "age": 30,
                "email": "profile@example.com",
            },
        }
        assert result == expected

    def test_serialize_falls_back_to_standard_dataclass(self):
        """Test that regular dataclasses still work when dataclasses-json is available."""
        user = SimpleUser(name="Standard User", age=30)
        result = serialize(user)

        # Should still work with standard dataclass
        assert result == {"name": "Standard User", "age": 30}


class TestSerializeErrorHandling:
    """Test error handling in serialization."""

    def test_serialize_unsupported_type_raises_error(self):
        """Test that unsupported types raise SerializationError."""
        plain_obj = PlainClass("test")

        with pytest.raises(SerializationError, match="Unsupported model type"):
            serialize(plain_obj)

    def test_serialize_none_raises_error(self):
        """Test that None raises SerializationError."""
        with pytest.raises(SerializationError, match="Unsupported model type"):
            serialize(None)

    def test_serialize_primitive_types_raise_error(self):
        """Test that primitive types raise SerializationError."""
        primitives = [
            "string",
            123,
            45.67,
            True,
            [],
            {},
        ]

        for primitive in primitives:
            with pytest.raises(SerializationError, match="Unsupported model type"):
                serialize(primitive)

    def test_serialize_unsupported_custom_class_raises_error(self):
        """Test that custom classes without dataclass/pydantic support raise error."""
        plain_obj = PlainClass("test")

        with pytest.raises(SerializationError, match="Unsupported model type"):
            serialize(plain_obj)


class TestDeserializeDataclasses:
    """Test deserialization to dataclass objects."""

    def test_deserialize_simple_dataclass(self):
        """Test deserializing to a simple dataclass."""
        data = {"name": "Alice", "age": 30}
        result = deserialize(data, SimpleUser)

        assert isinstance(result, SimpleUser)
        assert result.name == "Alice"
        assert result.age == 30

    def test_deserialize_complex_dataclass_with_defaults(self):
        """Test deserializing to complex dataclass using defaults."""
        data = {"name": "Bob", "age": 25}
        result = deserialize(data, ComplexUser)

        assert isinstance(result, ComplexUser)
        assert result.name == "Bob"
        assert result.age == 25
        assert result.email is None  # Default value
        assert result.active is True  # Default value
        assert result.metadata is None  # Default value

    def test_deserialize_complex_dataclass_with_all_fields(self):
        """Test deserializing with all fields provided."""
        data = {
            "name": "Charlie",
            "age": 35,
            "email": "charlie@example.com",
            "active": False,
            "metadata": {"role": "admin"},
        }
        result = deserialize(data, ComplexUser)

        assert isinstance(result, ComplexUser)
        assert result.name == "Charlie"
        assert result.age == 35
        assert result.email == "charlie@example.com"
        assert result.active is False
        assert result.metadata == {"role": "admin"}

    def test_deserialize_with_missing_required_fields_raises_error(self):
        """Test that missing required fields raise appropriate errors."""
        # Missing 'age' field
        data = {"name": "Incomplete"}

        with pytest.raises(
            TypeError
        ):  # dataclass will raise TypeError for missing args
            deserialize(data, SimpleUser)

    def test_deserialize_with_extra_fields_raises_error(self):
        """Test that extra fields in data raise TypeError for dataclasses."""
        data = {
            "name": "Extra",
            "age": 25,
            "unknown_field": "ignored",
            "another_extra": 123,
        }

        # Dataclasses don't ignore extra fields - they raise TypeError
        with pytest.raises(TypeError):
            deserialize(data, SimpleUser)

    def test_deserialize_accepts_compatible_types(self):
        """Test that dataclasses accept compatible types without conversion."""
        # String instead of int for age - dataclasses don't enforce strict typing
        data = {"name": "Number", "age": "30"}

        # This actually works - dataclasses accept any value for fields
        result = deserialize(data, SimpleUser)
        assert result.name == "Number"
        assert result.age == "30"  # String is preserved, no conversion


class TestDeserializePydanticModels:
    """Test deserialization to Pydantic models (when available)."""

    def test_deserialize_pydantic_model_when_available(self):
        """Test deserializing to Pydantic model when pydantic is available."""
        try:
            from pydantic import BaseModel

            class PydanticUser(BaseModel):
                name: str
                age: int

            data = {"name": "Pydantic User", "age": 25}
            result = deserialize(data, PydanticUser)

            assert isinstance(result, PydanticUser)
            assert result.name == "Pydantic User"
            assert result.age == 25

        except ImportError:
            pytest.skip("Pydantic not available")

    def test_deserialize_works_with_dataclass_regardless_of_pydantic(self):
        """Test that deserialization works with dataclasses regardless of pydantic."""
        data = {"name": "Fallback User", "age": 30}
        result = deserialize(data, SimpleUser)

        # Should work with dataclass
        assert isinstance(result, SimpleUser)
        assert result.name == "Fallback User"
        assert result.age == 30


class TestDeserializeDataclassesJson:
    """Test deserialization with dataclasses-json support."""

    def test_deserialize_dataclasses_json_when_available(self):
        """Test deserializing to dataclass with dataclasses-json when available."""
        if not DATACLASSES_JSON_AVAILABLE:
            pytest.skip("dataclasses-json not available")

        data = {"name": "JSON User", "age": 25}
        result = deserialize(data, JsonEnabledUser)

        assert isinstance(result, JsonEnabledUser)
        assert result.name == "JSON User"
        assert result.age == 25

    def test_deserialize_nested_dataclasses_json(self):
        """Test deserializing nested dataclasses with dataclasses-json."""
        if not DATACLASSES_JSON_AVAILABLE:
            pytest.skip("dataclasses-json not available")

        data = {
            "name": "Main User",
            "profile": {
                "name": "Profile User",
                "age": 30,
                "email": "profile@example.com",
            },
        }
        result = deserialize(data, JsonEnabledNestedUser)

        assert isinstance(result, JsonEnabledNestedUser)
        assert result.name == "Main User"
        assert isinstance(result.profile, JsonEnabledProfile)
        assert result.profile.name == "Profile User"
        assert result.profile.age == 30
        assert result.profile.email == "profile@example.com"

    def test_deserialize_nested_with_defaults(self):
        """Test deserializing nested dataclasses with default values."""
        if not DATACLASSES_JSON_AVAILABLE:
            pytest.skip("dataclasses-json not available")

        data = {
            "name": "Main User",
            "profile": {
                "name": "Profile User",
                "age": 30,
                # email will use default
            },
        }
        result = deserialize(data, JsonEnabledNestedUser)

        assert isinstance(result, JsonEnabledNestedUser)
        assert result.name == "Main User"
        assert isinstance(result.profile, JsonEnabledProfile)
        assert result.profile.name == "Profile User"
        assert result.profile.age == 30
        assert result.profile.email == "default@example.com"  # Default value

    def test_deserialize_falls_back_to_standard_dataclass(self):
        """Test that regular dataclasses still work when dataclasses-json is available."""
        data = {"name": "Standard User", "age": 30}
        result = deserialize(data, SimpleUser)

        # Should still work with standard dataclass
        assert isinstance(result, SimpleUser)
        assert result.name == "Standard User"
        assert result.age == 30


class TestDeserializeErrorHandling:
    """Test error handling in deserialization."""

    def test_deserialize_none_model_raises_error(self):
        """Test that None model raises DeserializationError."""
        data = {"name": "Test", "age": 25}

        with pytest.raises(DeserializationError, match="No model provided"):
            deserialize(data, None)

    def test_deserialize_unsupported_model_raises_error(self):
        """Test that unsupported model types raise DeserializationError."""
        data = {"name": "Test", "age": 25}

        with pytest.raises(DeserializationError, match="Unable to deserialize"):
            deserialize(data, PlainClass)

    def test_deserialize_unsupported_model_type(self):
        """Test that unsupported model types raise DeserializationError."""
        data = {"name": "Test", "age": 25}

        with pytest.raises(DeserializationError, match="Unable to deserialize"):
            deserialize(data, PlainClass)

    def test_deserialize_invalid_data_structure(self):
        """Test deserialization with invalid data structure."""
        # Wrong data type (not a dict)
        with pytest.raises(TypeError):
            deserialize("not a dict", SimpleUser)

        # None data
        with pytest.raises(TypeError):
            deserialize(None, SimpleUser)


class TestSerializationRoundTrip:
    """Test serialization and deserialization round trips."""

    def test_simple_dataclass_round_trip(self):
        """Test serialize -> deserialize round trip for simple dataclass."""
        original = SimpleUser(name="Round Trip", age=42)

        # Serialize
        data = serialize(original)

        # Deserialize
        restored = deserialize(data, SimpleUser)

        # Should be equal but different objects
        assert restored == original
        assert restored is not original

    def test_complex_dataclass_round_trip(self):
        """Test round trip for complex dataclass with all field types."""
        metadata = {"role": "admin", "permissions": ["read", "write"]}
        original = ComplexUser(
            name="Complex",
            age=35,
            email="complex@example.com",
            active=True,
            metadata=metadata,
        )

        # Serialize
        data = serialize(original)

        # Deserialize
        restored = deserialize(data, ComplexUser)

        # Should be equal
        assert restored == original
        assert restored.metadata == metadata

    def test_round_trip_preserves_none_values(self):
        """Test that None values are preserved in round trip."""
        original = ComplexUser(name="None Test", age=0, email=None, active=False)

        # Serialize
        data = serialize(original)

        # Deserialize
        restored = deserialize(data, ComplexUser)

        assert restored == original
        assert restored.email is None
        assert restored.metadata is None

    def test_nested_dataclass_serialization_only(self):
        """Test serialization of nested dataclass structures."""
        profile = SimpleUser(name="Nested Profile", age=28)
        original = NestedUser(name="Nested Main", profile=profile)

        # Serialize
        data = serialize(original)

        # Should produce nested dict structure
        expected = {
            "name": "Nested Main",
            "profile": {"name": "Nested Profile", "age": 28},
        }
        assert data == expected

    def test_nested_dataclass_round_trip_with_dataclasses_json(self):
        """Test complete round trip for nested dataclasses with dataclasses-json."""
        if not DATACLASSES_JSON_AVAILABLE:
            pytest.skip("dataclasses-json not available")

        profile = JsonEnabledProfile(
            name="Nested Profile", age=28, email="nested@example.com"
        )
        original = JsonEnabledNestedUser(name="Nested Main", profile=profile)

        # Serialize
        data = serialize(original)

        # Deserialize
        restored = deserialize(data, JsonEnabledNestedUser)

        # Should be equal and nested object should be properly restored
        assert restored.name == original.name
        assert isinstance(restored.profile, JsonEnabledProfile)
        assert restored.profile.name == original.profile.name
        assert restored.profile.age == original.profile.age
        assert restored.profile.email == original.profile.email


class TestExceptionTypes:
    """Test custom exception types."""

    def test_serialization_error_inheritance(self):
        """Test that SerializationError inherits from Exception."""
        error = SerializationError("test message")

        assert isinstance(error, Exception)
        assert str(error) == "test message"

    def test_deserialization_error_inheritance(self):
        """Test that DeserializationError inherits from Exception."""
        error = DeserializationError("test message")

        assert isinstance(error, Exception)
        assert str(error) == "test message"

    def test_exception_messages_are_descriptive(self):
        """Test that exceptions provide helpful error messages."""
        plain_obj = PlainClass("test")

        with pytest.raises(SerializationError) as exc_info:
            serialize(plain_obj)

        error_message = str(exc_info.value)
        assert "Unsupported model type" in error_message
        assert "PlainClass" in error_message

    def test_deserialization_error_includes_model_info(self):
        """Test that deserialization errors include model information."""
        data = {"test": "data"}

        with pytest.raises(DeserializationError) as exc_info:
            deserialize(data, PlainClass)

        error_message = str(exc_info.value)
        assert "Unable to deserialize" in error_message
        assert "PlainClass" in error_message


class TestSerializationLogging:
    """Test that serialization functions work correctly (logging is internal)."""

    def test_serialize_dataclass_works_correctly(self):
        """Test that dataclass serialization works correctly."""
        user = SimpleUser(name="Log Test", age=25)
        result = serialize(user)

        # Should successfully serialize
        assert result == {"name": "Log Test", "age": 25}

    def test_serialize_error_raises_correctly(self):
        """Test that serialization errors are raised correctly."""
        plain_obj = PlainClass("test")

        with pytest.raises(SerializationError, match="Unsupported model type"):
            serialize(plain_obj)

    def test_deserialize_dataclass_works_correctly(self):
        """Test that dataclass deserialization works correctly."""
        data = {"name": "Log Test", "age": 25}
        result = deserialize(data, SimpleUser)

        assert isinstance(result, SimpleUser)
        assert result.name == "Log Test"
        assert result.age == 25

    def test_deserialize_error_raises_correctly(self):
        """Test that deserialization errors are raised correctly."""
        data = {"test": "data"}

        with pytest.raises(DeserializationError, match="Unable to deserialize"):
            deserialize(data, PlainClass)


class TestEdgeCases:
    """Test edge cases and boundary conditions."""

    def test_serialize_empty_dataclass(self):
        """Test serializing dataclass with no fields."""

        @dataclass
        class EmptyDataclass:
            pass

        empty_obj = EmptyDataclass()
        result = serialize(empty_obj)

        assert result == {}

    def test_deserialize_empty_data_to_dataclass_with_defaults(self):
        """Test deserializing empty data to dataclass with all defaults."""

        @dataclass
        class AllDefaults:
            name: str = "default"
            age: int = 0

        result = deserialize({}, AllDefaults)

        assert result.name == "default"
        assert result.age == 0

    def test_serialize_dataclass_with_special_types(self):
        """Test serializing dataclass with special Python types."""

        @dataclass
        class SpecialTypes:
            name: str
            items: list
            mapping: dict
            optional: Optional[str]

        obj = SpecialTypes(
            name="special", items=[1, 2, 3], mapping={"key": "value"}, optional=None
        )

        result = serialize(obj)

        assert result == {
            "name": "special",
            "items": [1, 2, 3],
            "mapping": {"key": "value"},
            "optional": None,
        }

    def test_round_trip_with_complex_nested_structures(self):
        """Test round trip with deeply nested data structures."""

        @dataclass
        class NestedData:
            data: Dict[str, Any]

        complex_data = {
            "users": [
                {"name": "User1", "roles": ["admin", "user"]},
                {"name": "User2", "roles": ["user"]},
            ],
            "config": {
                "timeout": 30,
                "retries": 3,
                "endpoints": {
                    "api": "https://api.example.com",
                    "auth": "https://auth.example.com",
                },
            },
        }

        original = NestedData(data=complex_data)

        # Serialize and deserialize
        serialized = serialize(original)
        restored = deserialize(serialized, NestedData)

        assert restored == original
        assert restored.data == complex_data


class TestIntegrationWithOtherModules:
    """Test integration patterns that might be used with other rehttpx modules."""

    def test_serialization_suitable_for_json_requests(self):
        """Test that serialized data is suitable for JSON HTTP requests."""
        user = ComplexUser(
            name="API User", age=30, email="api@example.com", metadata={"source": "api"}
        )

        result = serialize(user)

        # Should be JSON-serializable
        import json

        json_str = json.dumps(result)  # Should not raise
        parsed_back = json.loads(json_str)

        assert parsed_back == result

    def test_deserialization_from_json_response_data(self):
        """Test deserializing from typical JSON response data."""
        # Simulate JSON response data
        import json

        json_data = '{"name": "Response User", "age": 25, "email": "response@example.com", "active": true}'

        parsed_data = json.loads(json_data)
        result = deserialize(parsed_data, ComplexUser)

        assert isinstance(result, ComplexUser)
        assert result.name == "Response User"
        assert result.age == 25
        assert result.email == "response@example.com"
        assert result.active is True
