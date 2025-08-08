---
title: ReHTTPX - Resilient API Integration for Python
description: A modern async HTTP client library for building resilient, production-grade API integrations
hide_comments: true
---

# ReHTTPX

**ReHTTPX** is a modern, async-only HTTP client library built on [httpx](https://www.python-httpx.org/) designed specifically for **building resilient, production-grade API integrations** in Python 3.10+.

<div class="grid cards" markdown>

- :material-rocket-launch: **[Quick Start](getting_started/installation.md)**

  Get up and running with ReHTTPX in minutes

- :octicons-book-16: **[Core Concepts](concepts/index.md)**

  Learn the key concepts and patterns

- :fontawesome-solid-book-open-reader: **[Guides](guides/index.md)**

  See detailed guides for specific features

- :material-chef-hat: **[Cookbook](cookbook/index.md)**

  Find solutions to common integration scenarios

</div>

## Key Features

### Built for API Integration

ReHTTPX is specifically designed for API integrations, with features to handle the real-world challenges of working with external services:

- **Result pattern** for predictable error handling - no more try/except everywhere
- **Advanced resilience features** including retries, rate limiting, circuit breaking, and caching
- **Middleware architecture** for extensibility and customization
- **Integrated metrics** for observability

```python
from rehttpx import Client, ClientConfig, Result
import asyncio

async def main():
    config = ClientConfig(
        base_url="https://api.example.com",
        # Built-in resilience features
        retry={"total": 3},
        rate_limit={"calls_per_second": 10},
        circuit_breaker={"enabled": True}
    )

    async with Client(config=config) as client:
        # Pattern matching for elegant error handling (Python 3.10+)
        result = await client.get("/products/1234")

        match result:
            case Result(is_success=True, data=data):
                print(f"Product: {data['name']}")
            case Result(error=error):
                print(f"Error: {error}")

asyncio.run(main())
```

## When to Use ReHTTPX

ReHTTPX is ideal for scenarios where you need:

- **Resilient API Integration**: When working with external APIs that may experience downtime, rate limits, or other production challenges
- **Clean Error Handling**: When you want to use Python 3.10's pattern matching for elegant error handling
- **Advanced Resilience Features**: When you need features like circuit breaking and rate limiting without building them yourself
- **Observability**: When you need to monitor and understand your API dependencies

## Who Is It For?

- **API Integration Developers**: Building connections to external services and APIs
- **Backend Developers**: Creating reliable services that depend on external APIs
- **Platform Engineers**: Ensuring resilient communication between distributed systems

## Getting Started

Ready to dive in? Start with our [installation guide](getting_started/installation.md) and [first steps tutorial](getting_started/first_steps.md).

<script>
  // This script only runs in MkDocs, not on GitHub
  var hideGitHubVersion = function() {
    document.querySelectorAll('.github-only').forEach(el => el.style.display = 'none');
  };

  // Handle both initial load and subsequent navigation
  document.addEventListener('DOMContentLoaded', hideGitHubVersion);
  document$.subscribe(hideGitHubVersion);
</script>

<style>
.md-header__topic {
  display: none;
}
</style>
