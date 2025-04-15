"""
Utility functions for cache key generation.

This module provides helper functions used by various key builder implementations.
"""

from typing import Dict, List, Tuple, Any
from urllib.parse import parse_qsl, urlparse


def normalize_query_params(params: Dict[str, Any]) -> List[Tuple[str, str]]:
    """Normalize query parameters for consistent cache key generation.

    Args:
        params: Dictionary of query parameters

    Returns:
        Sorted list of parameter name-value tuples
    """
    # Convert all values to strings and sort by key
    normalized_params = []

    for key, value in params.items():
        # Handle lists/tuples of values
        if isinstance(value, (list, tuple)):
            for v in value:
                normalized_params.append((key, str(v)))
        else:
            normalized_params.append((key, str(value)))

    return sorted(normalized_params)


def extract_url_query_params(url: str) -> Dict[str, str]:
    """Extract query parameters from a URL string.

    Args:
        url: URL string to parse

    Returns:
        Dictionary of query parameters
    """
    parsed_url = urlparse(url)
    return dict(parse_qsl(parsed_url.query, keep_blank_values=True))
