"""Secure secret value handling with safe string representation.

This module provides the :class:`Secret` class for securely handling sensitive
data like API keys, passwords, tokens, and other confidential information.
The class prevents accidental exposure of secret values in logs, debug output,
or string representations while maintaining full functionality for authorized access.

Key Features
------------
* **Safe string representation** - Secrets are masked in str() and repr() output
* **Type safety** - Generic type support for different secret value types
* **Equality comparison** - Secure comparison of secret values
* **Hash support** - Can be used in sets and as dictionary keys
* **Explicit access** - Secrets must be explicitly retrieved via get_secret_value()
* **Memory safety** - No accidental exposure through standard Python operations

Security Considerations
-----------------------
* Secret values are stored in memory and may be visible in memory dumps
* Use secure memory clearing techniques for highly sensitive data if needed
* Always use HTTPS when transmitting secret values over networks
* Consider using environment variables or secure vaults for secret storage
* Avoid logging or printing secret values in production environments

Quick Start
-----------
Basic usage with API keys::

    >>> from rehttpx.util.secret import Secret
    >>>
    >>> api_key = Secret("sk-1234567890abcdef")
    >>> print(api_key)  # Safe - shows masked value
    **********
    >>>
    >>> # Explicit access when needed
    >>> headers = {"Authorization": f"Bearer {api_key.get_secret_value()}"}

Type-safe secrets::

    >>> password = Secret[str]("my-secure-password")
    >>> token = Secret[bytes](b"binary-token-data")
    >>>
    >>> # Type hints are preserved
    >>> def authenticate(secret: Secret[str]) -> bool:
    ...     return len(secret.get_secret_value()) > 8

Comparison and hashing::

    >>> secret1 = Secret("value")
    >>> secret2 = Secret("value")
    >>> secret3 = Secret("different")
    >>>
    >>> secret1 == secret2  # True - same value
    >>> secret1 == secret3  # False - different value
    >>>
    >>> # Can be used in sets and dicts
    >>> secret_set = {secret1, secret2, secret3}
    >>> len(secret_set)  # 2 - secret1 and secret2 are equal

HTTP client integration::

    >>> from rehttpx import ReClient
    >>>
    >>> api_secret = Secret("your-api-key")
    >>>
    >>> async with ReClient() as client:
    ...     response = await client.get(
    ...         "https://api.example.com/data",
    ...         headers={"X-API-Key": api_secret.get_secret_value()}
    ...     )

Components
----------
* :class:`Secret` - Generic secret value container with safe string representation
"""

from typing import Any, Generic, TypeVar

SecretType = TypeVar("SecretType")


class Secret(Generic[SecretType]):
    """Generic container for sensitive data with secure string representation.

    This class wraps sensitive values like API keys, passwords, and tokens
    to prevent accidental exposure in logs, debug output, or string operations.
    The secret value is only accessible through explicit method calls, ensuring
    that sensitive data doesn't leak through standard Python operations.

    The class is generic and supports any type of secret value while maintaining
    type safety and providing secure comparison and hashing capabilities.

    Security Features:
    * String representation shows masked value ("**********")
    * Repr shows class name with masked value
    * Explicit access required via get_secret_value()
    * Secure equality comparison between secrets
    * Hash support for use in collections

    Type Safety:
    * Generic type parameter preserves secret value type
    * Type hints work correctly with Secret[T] annotations
    * Runtime type checking supported

    Args:
        secret_value: The sensitive value to protect. Can be any type.

    Examples:
        Basic secret handling::

            >>> api_key = Secret("sk-1234567890abcdef")
            >>> print(f"Using key: {api_key}")  # Safe
            Using key: **********
            >>>
            >>> # Explicit access when needed
            >>> actual_key = api_key.get_secret_value()
            >>> "sk-1234567890abcdef"

        Type-specific secrets::

            >>> password = Secret[str]("secure-password")
            >>> binary_token = Secret[bytes](b"\\x00\\x01\\x02")
            >>> numeric_pin = Secret[int](1234)
            >>>
            >>> # Type information is preserved
            >>> isinstance(password.get_secret_value(), str)  # True

        Comparison and collections::

            >>> secret1 = Secret("value")
            >>> secret2 = Secret("value")
            >>> secret1 == secret2  # True
            >>>
            >>> secrets = {secret1, secret2}  # Set with one unique secret
            >>> len(secrets)  # 1
    """

    def __init__(self, secret_value: SecretType) -> None:
        self._secret_value: SecretType = secret_value

    def get_secret_value(self) -> SecretType:
        """Get the actual secret value.

        This is the only way to access the actual secret value. Use this
        method when you need to use the secret value for authentication,
        API calls, or other operations that require the actual value.

        Security Note:
            Be careful when using the returned value. Avoid logging,
            printing, or storing it in places where it might be exposed.

        Returns:
            The original secret value with its original type preserved.

        Example:
            >>> secret = Secret("my-api-key")
            >>> headers = {"Authorization": f"Bearer {secret.get_secret_value()}"}
        """
        return self._secret_value

    def __eq__(self, other: Any) -> bool:
        """Compare two Secret instances for equality.

        Two secrets are considered equal if they are both Secret instances
        and their secret values are equal. This allows for secure comparison
        without exposing the actual values.

        Args:
            other: Another object to compare with.

        Returns:
            True if both objects are Secret instances with equal values.

        Example:
            >>> secret1 = Secret("value")
            >>> secret2 = Secret("value")
            >>> secret1 == secret2  # True
        """
        return (
            isinstance(other, self.__class__)
            and self.get_secret_value() == other.get_secret_value()
        )

    def __hash__(self) -> int:
        """Generate hash for the secret value.

        This allows Secret instances to be used in sets and as dictionary
        keys. The hash is based on the secret value, so secrets with the
        same value will have the same hash.

        Returns:
            Hash value based on the secret value.

        Example:
            >>> secret1 = Secret("value")
            >>> secret2 = Secret("value")
            >>> hash(secret1) == hash(secret2)  # True
        """
        return hash(self.get_secret_value())

    def __str__(self) -> str:
        """Return masked string representation.

        This method ensures that the secret value is never exposed in
        string operations, logging, or debug output. Empty secrets show
        as empty strings, while non-empty secrets show as asterisks.

        Returns:
            Masked representation ("**********" or "" for empty secrets).

        Example:
            >>> secret = Secret("sensitive-data")
            >>> str(secret)
            '**********'
            >>> print(f"Secret: {secret}")  # Safe
            Secret: **********
        """
        return str(self._display())

    def __repr__(self) -> str:
        """Return masked repr representation.

        This method provides a safe representation for debugging and
        development that doesn't expose the secret value. The format
        shows the class name with the masked value.

        Returns:
            String in format "Secret('**********')" or "Secret('')".

        Example:
            >>> secret = Secret("api-key")
            >>> repr(secret)
            "Secret('**********')"
        """
        return f"{self.__class__.__name__}({self._display()!r})"

    def _display(self) -> str:
        """Generate the masked display value.

        Internal method that generates the masked representation used
        by __str__ and __repr__. Returns asterisks for non-empty secrets
        and empty string for empty/falsy secrets.

        Returns:
            "**********" for non-empty secrets, "" for empty secrets.
        """
        return "**********" if self._secret_value else ""
