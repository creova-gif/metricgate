# Security & Responsible Disclosure Policy (`metricgate`)

## Core Security Principles
- **Security & Privacy by Design:** Every external input is untrusted; enforce strict schema validation, authentication, tenant isolation, and least privilege.
- **Lawful Data Rights & Portability:** Customer data is never reused for model training without explicit written authorization and remains exportable in open formats.
- **Secrets Hygiene:** Zero hardcoded credentials, private keys, or PII in source control or plaintext logs.
- **Threat Modeling:** Maintain `docs/THREAT_MODEL.md` (STRIDE) alongside every architectural change.

## Reporting a Vulnerability
Please report suspected security vulnerabilities privately to the repository maintainers with reproduction steps and impact assessment rather than opening a public issue.
