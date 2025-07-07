"""Tests for cache key builder utility functions."""

from typing import Dict, Any

from rehttpx.cache.key_builder.utils import (
    normalize_query_params,
    extract_url_query_params,
)


class TestNormalizeQueryParams:
    """Test normalize_query_params function."""

    def test_empty_params(self):
        """Test normalization of empty parameters."""
        result = normalize_query_params({})
        assert result == []

    def test_simple_string_params(self):
        """Test normalization of simple string parameters."""
        params = {"key1": "value1", "key2": "value2"}
        result = normalize_query_params(params)

        # Should be sorted by key name
        expected = [("key1", "value1"), ("key2", "value2")]
        assert result == expected

    def test_params_sorting(self):
        """Test that parameters are sorted by key name."""
        params = {"z": "last", "a": "first", "m": "middle"}
        result = normalize_query_params(params)

        expected = [("a", "first"), ("m", "middle"), ("z", "last")]
        assert result == expected

    def test_numeric_values(self):
        """Test normalization of numeric parameter values."""
        params = {"int_param": 42, "float_param": 3.14, "zero": 0}
        result = normalize_query_params(params)

        expected = [("float_param", "3.14"), ("int_param", "42"), ("zero", "0")]
        assert result == expected

    def test_boolean_values(self):
        """Test normalization of boolean parameter values."""
        params = {"true_param": True, "false_param": False}
        result = normalize_query_params(params)

        expected = [("false_param", "False"), ("true_param", "True")]
        assert result == expected

    def test_none_values(self):
        """Test normalization of None parameter values."""
        params = {"none_param": None, "normal_param": "value"}
        result = normalize_query_params(params)

        expected = [("none_param", "None"), ("normal_param", "value")]
        assert result == expected

    def test_list_values(self):
        """Test normalization of list parameter values."""
        params = {
            "list_param": ["value1", "value2", "value3"],
            "single_param": "single",
        }
        result = normalize_query_params(params)

        expected = [
            ("list_param", "value1"),
            ("list_param", "value2"),
            ("list_param", "value3"),
            ("single_param", "single"),
        ]
        assert result == expected

    def test_tuple_values(self):
        """Test normalization of tuple parameter values."""
        params = {"tuple_param": ("first", "second"), "normal_param": "normal"}
        result = normalize_query_params(params)

        expected = [
            ("normal_param", "normal"),
            ("tuple_param", "first"),
            ("tuple_param", "second"),
        ]
        assert result == expected

    def test_mixed_list_types(self):
        """Test normalization of lists with mixed types."""
        params = {"mixed_list": [1, "string", True, None, 3.14]}
        result = normalize_query_params(params)

        # Results are sorted by (key, value), so string values are sorted
        expected = [
            ("mixed_list", "1"),
            ("mixed_list", "3.14"),
            ("mixed_list", "None"),
            ("mixed_list", "True"),
            ("mixed_list", "string"),
        ]
        assert result == expected

    def test_empty_list_values(self):
        """Test normalization of empty list values."""
        params = {"empty_list": [], "empty_tuple": (), "normal_param": "value"}
        result = normalize_query_params(params)

        # Empty lists/tuples should produce no entries
        expected = [("normal_param", "value")]
        assert result == expected

    def test_complex_mixed_case(self):
        """Test complex case with mixed parameter types."""
        params = {
            "z_string": "last",
            "a_list": ["item1", "item2"],
            "m_int": 42,
            "b_tuple": ("x", "y"),
            "c_bool": True,
            "n_none": None,
        }
        result = normalize_query_params(params)

        expected = [
            ("a_list", "item1"),
            ("a_list", "item2"),
            ("b_tuple", "x"),
            ("b_tuple", "y"),
            ("c_bool", "True"),
            ("m_int", "42"),
            ("n_none", "None"),
            ("z_string", "last"),
        ]
        assert result == expected

    def test_duplicate_values_in_list(self):
        """Test normalization preserves duplicate values in lists."""
        params = {"duplicates": ["value", "value", "different", "value"]}
        result = normalize_query_params(params)

        # Results are sorted, so "different" comes before "value"
        expected = [
            ("duplicates", "different"),
            ("duplicates", "value"),
            ("duplicates", "value"),
            ("duplicates", "value"),
        ]
        assert result == expected

    def test_special_characters(self):
        """Test normalization with special characters."""
        params = {
            "special": "value with spaces",
            "symbols": "!@#$%^&*()",
            "unicode": "héllo wörld 🌍",
        }
        result = normalize_query_params(params)

        expected = [
            ("special", "value with spaces"),
            ("symbols", "!@#$%^&*()"),
            ("unicode", "héllo wörld 🌍"),
        ]
        assert result == expected


class TestExtractUrlQueryParams:
    """Test extract_url_query_params function."""

    def test_url_without_query(self):
        """Test URL without query parameters."""
        url = "https://example.com/path"
        result = extract_url_query_params(url)
        assert result == {}

    def test_url_with_simple_query(self):
        """Test URL with simple query parameters."""
        url = "https://example.com/path?key1=value1&key2=value2"
        result = extract_url_query_params(url)

        expected = {"key1": "value1", "key2": "value2"}
        assert result == expected

    def test_url_with_empty_query(self):
        """Test URL with empty query string."""
        url = "https://example.com/path?"
        result = extract_url_query_params(url)
        assert result == {}

    def test_url_with_single_param(self):
        """Test URL with single query parameter."""
        url = "https://example.com/path?single=value"
        result = extract_url_query_params(url)

        expected = {"single": "value"}
        assert result == expected

    def test_url_with_empty_values(self):
        """Test URL with empty parameter values."""
        url = "https://example.com/path?empty=&blank&normal=value"
        result = extract_url_query_params(url)

        # keep_blank_values=True should preserve empty values
        expected = {"empty": "", "blank": "", "normal": "value"}
        assert result == expected

    def test_url_with_encoded_values(self):
        """Test URL with URL-encoded parameter values."""
        url = "https://example.com/path?encoded=hello%20world&symbol=%21%40%23"
        result = extract_url_query_params(url)

        expected = {"encoded": "hello world", "symbol": "!@#"}
        assert result == expected

    def test_url_with_special_characters(self):
        """Test URL with special characters in parameters."""
        url = "https://example.com/path?special=value+with+plus&spaces=value%20with%20spaces"
        result = extract_url_query_params(url)

        expected = {"special": "value with plus", "spaces": "value with spaces"}
        assert result == expected

    def test_url_with_repeated_params(self):
        """Test URL with repeated parameter names."""
        url = "https://example.com/path?multi=value1&multi=value2&single=value"
        result = extract_url_query_params(url)

        # parse_qsl returns dict, so last value wins for repeated keys
        expected = {"multi": "value2", "single": "value"}
        assert result == expected

    def test_url_with_numeric_values(self):
        """Test URL with numeric parameter values."""
        url = "https://example.com/path?int=42&float=3.14&zero=0"
        result = extract_url_query_params(url)

        # All values are returned as strings
        expected = {"int": "42", "float": "3.14", "zero": "0"}
        assert result == expected

    def test_url_with_boolean_like_values(self):
        """Test URL with boolean-like parameter values."""
        url = "https://example.com/path?true=true&false=false&yes=yes&no=no"
        result = extract_url_query_params(url)

        # All values are returned as strings
        expected = {"true": "true", "false": "false", "yes": "yes", "no": "no"}
        assert result == expected

    def test_url_with_unicode_values(self):
        """Test URL with unicode parameter values."""
        url = "https://example.com/path?unicode=héllo&emoji=🌍"
        result = extract_url_query_params(url)

        expected = {"unicode": "héllo", "emoji": "🌍"}
        assert result == expected

    def test_different_url_schemes(self):
        """Test with different URL schemes."""
        urls = [
            "http://example.com/path?param=value",
            "https://example.com/path?param=value",
            "ftp://example.com/path?param=value",
            "file:///path?param=value",
        ]

        for url in urls:
            result = extract_url_query_params(url)
            assert result == {"param": "value"}

    def test_url_with_fragment(self):
        """Test URL with fragment (should ignore fragment)."""
        url = "https://example.com/path?param=value#fragment"
        result = extract_url_query_params(url)

        expected = {"param": "value"}
        assert result == expected

    def test_url_with_port_and_path(self):
        """Test URL with port and complex path."""
        url = "https://api.example.com:8080/v1/users/123?filter=active&sort=name"
        result = extract_url_query_params(url)

        expected = {"filter": "active", "sort": "name"}
        assert result == expected

    def test_malformed_urls(self):
        """Test handling of malformed URLs."""
        # Missing protocol - should still work
        url = "example.com/path?param=value"
        result = extract_url_query_params(url)
        expected = {"param": "value"}
        assert result == expected

        # Just query string
        url = "?param=value&other=test"
        result = extract_url_query_params(url)
        expected = {"param": "value", "other": "test"}
        assert result == expected

    def test_edge_case_parameter_names(self):
        """Test edge cases in parameter names."""
        url = "https://example.com/path?=empty_name&normal=value&123=numeric_name"
        result = extract_url_query_params(url)

        expected = {"": "empty_name", "normal": "value", "123": "numeric_name"}
        assert result == expected


class TestUtilityFunctionsIntegration:
    """Test integration between utility functions."""

    def test_extract_then_normalize_workflow(self):
        """Test workflow of extracting then normalizing parameters."""
        # Start with URL
        url = "https://api.example.com/data?sort=name&filter=active&page=1"

        # Extract parameters
        extracted = extract_url_query_params(url)

        # Normalize parameters
        normalized = normalize_query_params(extracted)

        expected_normalized = [("filter", "active"), ("page", "1"), ("sort", "name")]
        assert normalized == expected_normalized

    def test_roundtrip_consistency(self):
        """Test that extract + normalize produces consistent results."""
        base_params = {"z": "last", "a": "first", "m": "middle"}

        # Direct normalization
        direct_normalized = normalize_query_params(base_params)

        # URL creation and extraction
        # Simulate URL creation (simplified)
        query_parts = [f"{k}={v}" for k, v in base_params.items()]
        url = f"https://example.com/path?{'&'.join(query_parts)}"

        extracted = extract_url_query_params(url)
        url_normalized = normalize_query_params(extracted)

        # Should produce same result
        assert direct_normalized == url_normalized

    def test_complex_integration_scenario(self):
        """Test complex integration scenario with multiple param types."""
        # Start with complex URL
        url = "https://api.example.com/search?q=python+django&tags=web&tags=python&limit=10&active=true"

        # Extract parameters
        extracted = extract_url_query_params(url)

        # Note: parse_qsl with dict() loses repeated params, so "tags" will only have last value
        expected_extracted = {
            "q": "python django",  # URL decoded
            "tags": "python",  # Last value wins
            "limit": "10",
            "active": "true",
        }
        assert extracted == expected_extracted

        # Normalize extracted parameters
        normalized = normalize_query_params(extracted)

        expected_normalized = [
            ("active", "true"),
            ("limit", "10"),
            ("q", "python django"),
            ("tags", "python"),
        ]
        assert normalized == expected_normalized

    def test_performance_with_large_params(self):
        """Test performance characteristics with large parameter sets."""
        # Create large parameter set
        large_params = {f"param_{i}": f"value_{i}" for i in range(100)}

        # Should handle normalization efficiently
        normalized = normalize_query_params(large_params)

        # Verify it's properly sorted and complete
        assert len(normalized) == 100
        assert normalized[0][0] == "param_0"
        assert normalized[-1][0] == "param_99"

        # Verify sorting
        keys = [item[0] for item in normalized]
        assert keys == sorted(keys)

    def test_edge_case_empty_inputs(self):
        """Test edge cases with empty inputs."""
        # Empty URL
        assert extract_url_query_params("") == {}

        # URL with just domain
        assert extract_url_query_params("https://example.com") == {}

        # Empty params dict
        assert normalize_query_params({}) == []

    def test_type_safety(self):
        """Test type safety of utility functions."""
        # normalize_query_params should handle Any values
        mixed_params: Dict[str, Any] = {
            "str": "string",
            "int": 42,
            "list": ["a", "b"],
            "none": None,
        }

        result = normalize_query_params(mixed_params)
        assert isinstance(result, list)
        for item in result:
            assert isinstance(item, tuple)
            assert len(item) == 2
            assert isinstance(item[0], str)  # Key is always string
            assert isinstance(item[1], str)  # Value is always string after conversion

        # extract_url_query_params should always return Dict[str, str]
        url_result = extract_url_query_params("https://example.com?test=value")
        assert isinstance(url_result, dict)
        for key, value in url_result.items():
            assert isinstance(key, str)
            assert isinstance(value, str)
