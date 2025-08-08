# ReHTTPX Documentation Philosophy

## Library Purpose and Scope

ReHTTPX is primarily intended for integrating with external APIs, focusing on building performant, resilient, production-grade HTTP API integrations. It builds upon the already great httpx library as a base, supporting only the async version. This purpose informs our documentation approach and priorities.

## Core Principles

The ReHTTPX documentation is built around the following core principles that guide all content development decisions.

### 1. Structure First, Details Later

We prioritize establishing a complete and coherent documentation structure before diving into detailed implementations. This ensures:

- A comprehensive overview of the library's capabilities
- Consistent navigation experience across all sections
- Deliberate placement of topics based on complexity and relatedness
- Early identification of documentation gaps

### 2. Progressive Disclosure

Information is presented in a way that gradually introduces complexity:

- **Basic Concepts First**: Core functionality is introduced before advanced features
- **Layered Depth**: Each topic starts with essential information before diving into details
- **Clear Advancement Path**: Users can follow a natural learning progression through the documentation
- **Advanced Topics Separation**: Complex or specialized topics are clearly marked and separated

### 3. Audience-Focused Content

All documentation is written with our primary audience in mind:

- **Primary Audience**: Application developers building integrations with external APIs who need resilience, performance, and production-grade features
- **Secondary Audience**: Developers looking to extend or customize ReHTTPX functionality
- **Content Relevance**: Each section addresses specific integration challenges and solutions
- **Assumed Knowledge**: Base Python knowledge and basic async concepts are assumed, with focus on applying these to API integration challenges

### 4. Balanced Examples

Code examples follow a consistent approach based on their location:

- **Main Documentation**: Focused, minimal examples that demonstrate a single concept clearly
- **Tutorials**: More comprehensive, step-by-step examples that build complete solutions
- **Cookbook**: Real-world examples addressing specific use cases
- **Advanced Sections**: Detailed examples showing customization and extension
- **API Diversity**: Examples use diverse APIs (weather, social, e-commerce, etc.) to demonstrate versatility
- **Modern Python**: All examples target Python 3.10+ to leverage modern language features

### 5. Consistency in Terminology and Patterns

Maintaining consistent language and patterns throughout:

- **Class and Method Names**: Using `Client` consistently across all documentation
- **Parameter Names**: Same naming conventions in text, code, and reference material
- **Formatting**: Consistent markdown formatting for similar content types
- **Code Style**: PEP 8 compliance in all code examples
- **Python 3.10+ Features**: Consistent use of pattern matching and other modern Python features
- **Async Patterns**: Consistent async/await patterns and context management

## Documentation Types and Purposes

### Getting Started

**Purpose**: Quick orientation and initial success
**Content Focus**: Minimal setup, basic request examples
**Success Metric**: User can make their first successful request

### Core Concepts

**Purpose**: Foundational understanding of library design
**Content Focus**: Key abstractions, design principles, common patterns
**Success Metric**: User understands the library's approach to HTTP requests

### Usage Guide

**Purpose**: Task-based instructions for common operations
**Content Focus**: How to accomplish specific tasks with focused examples
**Success Metric**: User can implement common patterns in their code

### Tutorials

**Purpose**: Guided learning through complete scenarios
**Content Focus**: Step-by-step instructions building functioning solutions
**Success Metric**: User can integrate multiple features together

### Convenience Authentication

**Purpose**: Document the provided authentication utilities (bearer token, header API key)
**Content Focus**: Examples for different scopes and configurations
**Success Metric**: User can implement authentication for their API integrations

### Cookbook

**Purpose**: Solutions for specific real-world use cases
**Content Focus**: Complete examples for common scenarios
**Success Metric**: User can adapt examples to their specific needs

### Advanced Topics

**Purpose**: In-depth coverage of complex features
**Content Focus**: Customization, extension, and internal mechanisms
**Success Metric**: Power users can extend and customize the library

### API Reference

**Purpose**: Complete technical reference
**Content Focus**: All classes, methods, parameters, and return values
**Success Metric**: Users can find detailed specifications when needed

## Writing Guidelines

### Voice and Tone

- **Clear and Direct**: Simple, straightforward language
- **Professional but Approachable**: Technical without being overly formal
- **Concise**: Information-dense without unnecessary words
- **Prescriptive when Appropriate**: Clear recommendations for best practices

### Code Examples

- **Runnable**: All examples should work when copied directly
- **Imports Included**: All necessary imports shown in examples
- **Context-Appropriate**: Example complexity matches the section purpose
- **Error Handling**: Appropriate error handling shown in examples
- **Type Annotations**: Used consistently in all examples

### Formatting and Organization

- **Consistent Headers**: Clear hierarchy of section headers
- **Bullet Lists**: Used for related items without strict ordering
- **Numbered Lists**: Used for sequential steps or prioritized items
- **Code Blocks**: Properly formatted with language specification
- **Tables**: Used for comparing options or parameters
- **Admonitions**: Used for notes, warnings, tips, and important information

## Integration with Code Base

- **Accuracy**: Documentation must reflect the current implementation
- **Version Alignment**: Documentation versions should match library versions
- **Example Testing**: Code examples should be regularly tested against the library
- **API Reference Generation**: Generated from code when possible to ensure accuracy

## Special Considerations

### API Integration Focus

- Emphasize solutions for common API integration challenges
- Prioritize resilience features (retries, circuit breaking, rate limiting)
- Examples should reflect real-world API integration scenarios

### Authentication as Convenience

- Present authentication utilities as convenience features, not core functionality
- Clarify that the current scope is limited to bearer token and header API key handlers
- Brief guidance on extending with custom httpx authentication handlers
- Note that complex authentication schemes may require custom implementation

### Middleware Documentation

- Brief mention in main documentation as a concept
- Detailed coverage only in advanced topics
- `RequestContext` explained only in the middleware implementation section

### Error Handling

- Balanced coverage - neither too brief nor too extensive
- Focus on common API error patterns rather than exhaustive class documentation
- Examples showing practical error handling for typical API integration scenarios
- Pattern matching examples for elegant error handling (Python 3.10+)

### Async-Only Implementation

- Clarify that the library only supports async usage
- Provide appropriate async context examples throughout
- Ensure all code samples use proper async patterns

### Versioning and Breaking Changes

- Clear marking of feature availability by version
- Documentation of breaking changes between versions
- Migration guides for significant changes

---

This philosophy serves as a guide for all documentation contributors to ensure a consistent, high-quality experience for users of the ReHTTPX library.
