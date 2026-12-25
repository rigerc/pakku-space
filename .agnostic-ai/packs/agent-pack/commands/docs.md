---
description: Search documentation for a library
argument-hint: <library-name>
---

# Documentation Lookup

::targets claude opencode pi
Search up-to-date documentation for library: **$ARGUMENTS**
::end
::target codex
Search up-to-date documentation for the library named in the text typed after this command.
::end

## Process

1. Find the official documentation with `WebSearch` (include the library name and version)
2. Use `WebFetch` to read the relevant documentation pages
3. Present a structured summary grounded in the fetched pages

## Expected Output Format

### [Library Name] - Documentation

**Version**: [version found]
**Source**: [official documentation URL]

#### Key Points
- [point 1]
- [point 2]
- [point 3]

#### Usage Example
```
[code example from docs]
```

#### Main APIs
- `function1()`: description
- `function2()`: description

#### Useful Links
- Official documentation
- GitHub repository

## Rules

- Always verify the library and version from official sources
- If not found, suggest alternatives or search via `WebSearch`
- Include practical code examples
