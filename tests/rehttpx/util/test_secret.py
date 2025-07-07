"""Comprehensive tests for Secret class functionality."""

from rehttpx.util.secret import Secret


class TestSecretBasicFunctionality:
    """Test basic Secret class functionality."""

    def test_secret_initialization(self):
        """Test Secret class initialization with different types."""
        # String secret
        str_secret = Secret("api-key")
        assert isinstance(str_secret, Secret)

        # Integer secret
        int_secret = Secret(12345)
        assert isinstance(int_secret, Secret)

        # Bytes secret
        bytes_secret = Secret(b"binary-data")
        assert isinstance(bytes_secret, Secret)

        # None secret
        none_secret = Secret(None)
        assert isinstance(none_secret, Secret)

    def test_get_secret_value(self):
        """Test getting the actual secret value."""
        # String value
        str_secret = Secret("my-secret")
        assert str_secret.get_secret_value() == "my-secret"

        # Integer value
        int_secret = Secret(42)
        assert int_secret.get_secret_value() == 42

        # Bytes value
        bytes_value = b"binary-secret"
        bytes_secret = Secret(bytes_value)
        assert bytes_secret.get_secret_value() == bytes_value

        # Complex object
        complex_value = {"key": "value", "nested": {"data": 123}}
        complex_secret = Secret(complex_value)
        assert complex_secret.get_secret_value() == complex_value

    def test_type_preservation(self):
        """Test that secret value types are preserved."""
        # String
        str_secret = Secret("test")
        assert isinstance(str_secret.get_secret_value(), str)

        # Integer
        int_secret = Secret(100)
        assert isinstance(int_secret.get_secret_value(), int)

        # Float
        float_secret = Secret(3.14)
        assert isinstance(float_secret.get_secret_value(), float)

        # List
        list_secret = Secret([1, 2, 3])
        assert isinstance(list_secret.get_secret_value(), list)

        # Dictionary
        dict_secret = Secret({"key": "value"})
        assert isinstance(dict_secret.get_secret_value(), dict)


class TestSecretStringRepresentation:
    """Test Secret string representation and masking."""

    def test_str_representation_non_empty(self):
        """Test string representation of non-empty secrets."""
        secret = Secret("sensitive-data")
        assert str(secret) == "**********"

        # Different values should all show the same mask
        secret2 = Secret("different-value")
        assert str(secret2) == "**********"

        # Non-string values
        int_secret = Secret(12345)
        assert str(int_secret) == "**********"

        bytes_secret = Secret(b"binary")
        assert str(bytes_secret) == "**********"

    def test_str_representation_empty(self):
        """Test string representation of empty/falsy secrets."""
        # Empty string
        empty_str = Secret("")
        assert str(empty_str) == ""

        # None
        none_secret = Secret(None)
        assert str(none_secret) == ""

        # Zero
        zero_secret = Secret(0)
        assert str(zero_secret) == ""

        # Empty list
        empty_list = Secret([])
        assert str(empty_list) == ""

        # Empty dict
        empty_dict = Secret({})
        assert str(empty_dict) == ""

        # False
        false_secret = Secret(False)
        assert str(false_secret) == ""

    def test_repr_representation(self):
        """Test repr representation of secrets."""
        # Non-empty secret
        secret = Secret("api-key")
        assert repr(secret) == "Secret('**********')"

        # Empty secret
        empty_secret = Secret("")
        assert repr(empty_secret) == "Secret('')"

        # None secret
        none_secret = Secret(None)
        assert repr(none_secret) == "Secret('')"

        # Different types still show masked in repr
        int_secret = Secret(123)
        assert repr(int_secret) == "Secret('**********')"

    def test_formatted_string_safety(self):
        """Test that secrets are safe in formatted strings."""
        secret = Secret("confidential")

        # f-string
        result = f"Using secret: {secret}"
        assert result == "Using secret: **********"

        # format method
        result = "Secret is: {}".format(secret)
        assert result == "Secret is: **********"

        # % formatting
        result = "Secret: %s" % secret
        assert result == "Secret: %s" % "**********"


class TestSecretEquality:
    """Test Secret equality comparison."""

    def test_equal_secrets(self):
        """Test equality of secrets with same values."""
        secret1 = Secret("same-value")
        secret2 = Secret("same-value")

        assert secret1 == secret2
        assert secret2 == secret1

        # Same value, different types
        int_secret1 = Secret(42)
        int_secret2 = Secret(42)
        assert int_secret1 == int_secret2

    def test_unequal_secrets(self):
        """Test inequality of secrets with different values."""
        secret1 = Secret("value1")
        secret2 = Secret("value2")

        assert secret1 != secret2
        assert secret2 != secret1

        # Different types
        str_secret = Secret("42")
        int_secret = Secret(42)
        assert str_secret != int_secret

    def test_equality_with_non_secret(self):
        """Test equality comparison with non-Secret objects."""
        secret = Secret("value")

        # Should not be equal to raw value
        assert secret != "value"
        assert "value" != secret

        # Should not be equal to other types
        assert secret != 42
        assert secret is not None
        assert secret != []
        assert secret != {}

    def test_equality_edge_cases(self):
        """Test equality with edge cases."""
        # Empty secrets
        empty1 = Secret("")
        empty2 = Secret("")
        assert empty1 == empty2

        # None secrets
        none1 = Secret(None)
        none2 = Secret(None)
        assert none1 == none2

        # Complex objects
        dict1 = Secret({"key": "value"})
        dict2 = Secret({"key": "value"})
        dict3 = Secret({"key": "different"})

        assert dict1 == dict2
        assert dict1 != dict3


class TestSecretHashing:
    """Test Secret hashing functionality."""

    def test_hash_consistency(self):
        """Test that hash values are consistent."""
        secret = Secret("test-value")

        # Multiple calls should return same hash
        hash1 = hash(secret)
        hash2 = hash(secret)
        assert hash1 == hash2

    def test_equal_secrets_same_hash(self):
        """Test that equal secrets have the same hash."""
        secret1 = Secret("same-value")
        secret2 = Secret("same-value")

        assert secret1 == secret2
        assert hash(secret1) == hash(secret2)

    def test_different_secrets_different_hash(self):
        """Test that different secrets generally have different hashes."""
        secret1 = Secret("value1")
        secret2 = Secret("value2")

        assert secret1 != secret2
        # Note: Different values can theoretically have same hash (collision)
        # but it's extremely unlikely for simple test cases
        assert hash(secret1) != hash(secret2)

    def test_secrets_in_set(self):
        """Test using secrets in sets."""
        secret1 = Secret("value1")
        secret2 = Secret("value2")
        secret3 = Secret("value1")  # Same as secret1

        # Create set with secrets
        secret_set = {secret1, secret2, secret3}

        # Should only have 2 unique secrets (secret1 and secret3 are equal)
        assert len(secret_set) == 2
        assert secret1 in secret_set
        assert secret2 in secret_set
        assert secret3 in secret_set

    def test_secrets_as_dict_keys(self):
        """Test using secrets as dictionary keys."""
        secret1 = Secret("key1")
        secret2 = Secret("key2")
        secret3 = Secret("key1")  # Same as secret1

        # Create dict with secret keys
        secret_dict = {secret1: "value1", secret2: "value2"}

        # Should be able to access with equal secret
        assert secret_dict[secret3] == "value1"
        assert secret_dict[secret1] == "value1"
        assert secret_dict[secret2] == "value2"

        # Should have 2 keys
        assert len(secret_dict) == 2


class TestSecretTypeHints:
    """Test Secret with type hints and generic typing."""

    def test_generic_type_usage(self):
        """Test Secret with generic type parameters."""
        # String secret with type hint
        str_secret: Secret[str] = Secret("string-value")
        assert str_secret.get_secret_value() == "string-value"

        # Integer secret with type hint
        int_secret: Secret[int] = Secret(42)
        assert int_secret.get_secret_value() == 42

        # Bytes secret with type hint
        bytes_secret: Secret[bytes] = Secret(b"binary")
        assert bytes_secret.get_secret_value() == b"binary"

    def test_type_checking_compatibility(self):
        """Test that Secret works with type checking patterns."""

        def process_string_secret(secret: Secret[str]) -> str:
            return f"Processing: {secret.get_secret_value()}"

        def process_int_secret(secret: Secret[int]) -> int:
            return secret.get_secret_value() * 2

        # These should work with type checkers
        str_secret = Secret("test")
        int_secret = Secret(21)

        result1 = process_string_secret(str_secret)
        assert result1 == "Processing: test"

        result2 = process_int_secret(int_secret)
        assert result2 == 42


class TestSecretSecurityFeatures:
    """Test security features of Secret class."""

    def test_no_accidental_exposure_in_exceptions(self):
        """Test that secrets don't leak in exception messages."""
        secret = Secret("sensitive-key")

        # When secret is part of an exception, it should be masked
        try:
            raise ValueError(f"Error with secret: {secret}")
        except ValueError as e:
            assert "sensitive-key" not in str(e)
            assert "**********" in str(e)

    def test_no_exposure_in_logging_format(self):
        """Test that secrets are safe when used in logging contexts."""
        secret = Secret("log-sensitive-data")

        # Simulate log message formatting
        log_message = f"Processing request with key: {secret}"
        assert "log-sensitive-data" not in log_message
        assert "**********" in log_message

        # Test with various formatting methods
        formats = [
            "Key: {}".format(secret),
            "Key: %s" % secret,
            f"Key: {secret}",
        ]

        for formatted in formats:
            assert "log-sensitive-data" not in formatted
            assert "**********" in formatted

    def test_explicit_access_required(self):
        """Test that secret values require explicit access."""
        secret = Secret("must-be-explicit")

        # These should NOT expose the secret
        assert str(secret) != "must-be-explicit"
        assert repr(secret) != "must-be-explicit"

        # This SHOULD expose the secret (explicit)
        assert secret.get_secret_value() == "must-be-explicit"

    def test_memory_pattern_safety(self):
        """Test common patterns that should be safe."""
        secret = Secret("memory-safe-test")

        # Convert to various types - should not expose
        list_with_secret = [secret]
        assert "memory-safe-test" not in str(list_with_secret)

        dict_with_secret = {"key": secret}
        assert "memory-safe-test" not in str(dict_with_secret)

        tuple_with_secret = (secret,)
        assert "memory-safe-test" not in str(tuple_with_secret)


class TestSecretEdgeCases:
    """Test edge cases and boundary conditions."""

    def test_very_large_secrets(self):
        """Test secrets with large values."""
        large_secret = Secret("x" * 10000)

        # Should still mask properly
        assert str(large_secret) == "**********"
        assert repr(large_secret) == "Secret('**********')"

        # Should preserve full value
        assert len(large_secret.get_secret_value()) == 10000

    def test_special_characters(self):
        """Test secrets with special characters."""
        special_chars = "!@#$%^&*()_+-=[]{}|;:,.<>?"
        special_secret = Secret(special_chars)

        assert str(special_secret) == "**********"
        assert special_secret.get_secret_value() == special_chars

    def test_unicode_secrets(self):
        """Test secrets with unicode characters."""
        unicode_secret = Secret("🔐🗝️💎🔒")

        assert str(unicode_secret) == "**********"
        assert unicode_secret.get_secret_value() == "🔐🗝️💎🔒"

    def test_whitespace_secrets(self):
        """Test secrets with whitespace."""
        # Spaces
        space_secret = Secret("   ")
        assert str(space_secret) == "**********"  # Non-empty, so masked

        # Tabs and newlines
        whitespace_secret = Secret("\t\n\r")
        assert str(whitespace_secret) == "**********"

        # Empty after strip should still preserve original
        assert space_secret.get_secret_value() == "   "

    def test_numeric_edge_cases(self):
        """Test numeric edge cases."""
        # Zero (falsy)
        zero_secret = Secret(0)
        assert str(zero_secret) == ""

        # Negative number
        negative_secret = Secret(-1)
        assert str(negative_secret) == "**********"

        # Float
        float_secret = Secret(3.14159)
        assert str(float_secret) == "**********"
        assert float_secret.get_secret_value() == 3.14159

    def test_boolean_secrets(self):
        """Test boolean secret values."""
        # True (truthy)
        true_secret = Secret(True)
        assert str(true_secret) == "**********"
        assert true_secret.get_secret_value() is True

        # False (falsy)
        false_secret = Secret(False)
        assert str(false_secret) == ""
        assert false_secret.get_secret_value() is False


class TestSecretUsagePatterns:
    """Test common usage patterns and integration scenarios."""

    def test_api_key_pattern(self):
        """Test typical API key usage pattern."""
        api_key = Secret("sk-1234567890abcdef")

        # Safe to print/log
        print(f"Initializing with API key: {api_key}")  # Shows masked

        # Explicit use in headers
        headers = {
            "Authorization": f"Bearer {api_key.get_secret_value()}",
            "X-API-Key": api_key.get_secret_value(),
        }

        assert headers["Authorization"] == "Bearer sk-1234567890abcdef"
        assert headers["X-API-Key"] == "sk-1234567890abcdef"

    def test_password_pattern(self):
        """Test password handling pattern."""
        password = Secret("super-secure-password-123!")

        # Safe in debug output
        debug_info = f"Connecting with password: {password}"
        assert "super-secure-password-123!" not in debug_info

        # Explicit use for authentication
        actual_password = password.get_secret_value()
        assert actual_password == "super-secure-password-123!"

    def test_configuration_pattern(self):
        """Test configuration with secrets pattern."""

        class Config:
            def __init__(self):
                self.database_password = Secret("db-secret-123")
                self.api_token = Secret("token-xyz-789")
                self.public_setting = "not-secret"

        config = Config()

        # Configuration object should be safe to inspect
        config_str = str(config.__dict__)
        assert "db-secret-123" not in config_str
        assert "token-xyz-789" not in config_str
        assert "not-secret" in config_str  # Public settings still visible

    def test_comparison_for_validation(self):
        """Test secret comparison for validation scenarios."""
        stored_password = Secret("correct-password")

        # Simulate user input validation
        user_input1 = Secret("correct-password")
        user_input2 = Secret("wrong-password")

        # Can safely compare secrets
        assert stored_password == user_input1  # Valid
        assert stored_password != user_input2  # Invalid

        # Don't need to expose actual values for comparison
        def validate_password(stored: Secret[str], provided: Secret[str]) -> bool:
            return stored == provided

        assert validate_password(stored_password, user_input1) is True
        assert validate_password(stored_password, user_input2) is False
