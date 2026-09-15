# External references used for gateway design

The gateway's remote MCP deployment boundary follows the official MCP documentation checked on 2026-09-16.

- Authorization specification: https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization
  - HTTP MCP servers act as OAuth resource servers.
  - Protected Resource Metadata is required for discovery.
  - Authorization server discovery uses OAuth metadata and/or OpenID Connect discovery.
  - OAuth 2.1, PKCE, resource indicators, least-privilege scopes, and issuer validation are relevant.
- Security best practices: https://modelcontextprotocol.io/docs/2026-07-28/tutorials/security/security_best_practices
  - MCP proxy servers need per-client consent to avoid confused-deputy behavior.
  - Redirect URIs must be exact; consent needs CSRF and clickjacking protections.
- Official Python SDK v2: https://py.sdk.modelcontextprotocol.io/
  - The SDK supports typed tools, resources, prompts, stdio, Streamable HTTP, and SSE.

The current project is a deterministic local gateway demo and does not claim to implement remote MCP OAuth.
