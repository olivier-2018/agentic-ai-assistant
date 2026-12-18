# apps/admin: the admin UI

The single-admin web interface: assistants and their versions, a playground, sessions and traces, the access and limits panel (visitor limits, active sessions, kill switch), guardrails and evaluations. It talks only to the private admin API (`/admin/v1`).

**Status:** placeholder. Built in milestone M4 (first version) and M5. No JavaScript libraries are added until then.

**Planned stack:** React, Vite, TypeScript, Tailwind CSS and shadcn/ui, managed with pnpm (Node.js long-term-support release).

## Must not

- Be reachable without the network restriction (private hostname with access list or VPN) **and** the admin login.
- Display secrets: they are write-only.
- Render recorded conversations or model output as HTML; show them as sanitized text.
- Call the public chat API with admin credentials, or the admin API from any other origin.

See [docs/architecture.md](../../docs/architecture.md) and [ADR 0001](../../docs/adr/0001-foundational-decisions.md) (sections 3 and 17).
