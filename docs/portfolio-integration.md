# Portfolio integration

Where the portfolio website (a separate repository) will change to use this assistant, planned for milestone M3 (after RAG, M2: [ADR 0002, section 11](adr/0002-evaluation-strategy.md#11-milestone-order-rag-before-portfolio-integration)). This page lists the touchpoints and the target state only. The changes themselves are planned and made in a session opened in the portfolio repository, never from this one.

Paths below are relative to the portfolio repository.

## How the pieces will connect

1. The visitor clicks the existing chat button. The existing floating dialog opens and shows the `<assistant-chat>` widget (through its React wrapper).
2. The widget talks only to the portfolio's own backend, under `/api/v1/assistant/`, so there are no cross-site requests.
3. The backend (acting as a BFF) checks and limits the request. It then passes the request to the assistant's `/v1` API with:
   - the service key;
   - the visitor's address in `X-Client-IP`;
   - an `X-Request-Id`.
4. The backend streams the answer back unchanged.

The contract is described in [contract.md](contract.md).

## Frontend touchpoints

| Where | Target |
| --- | --- |
| `client/src/components/Navbar.tsx` | Chat button unchanged |
| `client/src/components/ChatbotDialog.tsx` | Keeps the floating dialog, with a new title. Usable on narrow phone screens. Closing it stops any answer in progress; reopening it reloads the history from the server |
| `client/src/components/ChatbotWidget.tsx` | Replaced by the React wrapper of `<assistant-chat>` |
| Feature flag | `VITE_ASSISTANT_ENABLED`, plus an "assistant offline" state driven by `/health` |
| Settings, dependencies and `client/public/robots.txt` | The previous chat integration's settings and library are removed; crawler rules revisited |

## Backend touchpoints

| Where | Target |
| --- | --- |
| `src/routes/portfolio.routes.ts` | The previous chat integration's route and setting are removed |
| New proxy route under `/api/v1/assistant/` | See the rules below |
| `src/app.ts` (browser security policy) | Lists only what the site uses. The widget is served from the same origin and works under a strict policy, so nothing is added for it |
| Service key | Read from the environment or a secret store; never sent to the browser |

### Rules for the proxy route

The route adds the service key, so it must not become a door to anything else:

- **Fixed list of paths and methods:** only the assistant's public chat endpoints (`chat`, `session`, `session/end`, `info`) for the one configured assistant id. Everything else is refused. No wildcard forwarding.
- **Path safety:** encoded or relative path segments (`..`, `%2f` and similar) are refused before the request is built.
- **Outgoing headers built fresh:** never copied from the browser. In particular, a browser's `Authorization`, `X-Client-IP` or `X-Forwarded-For` is dropped. The backend sets the service key, the visitor's address (taken from trusted proxy hops only) and a request id.
- **Input checked and limited:** message size and body shape are validated, and the portfolio applies its own rate limit in addition to the assistant's.
- **Streaming:** the answer is passed through without buffering; closing the connection on the browser side closes it towards the assistant.
- **No admin access:** the service key is never accepted on admin routes, and the route never targets them.

## Proxy touchpoints

| Where | Target |
| --- | --- |
| `nginx.conf.template` (local production setup) | Streamed responses on the assistant route pass through without being held back. The assistant sends `X-Accel-Buffering: no` |
| Production reverse proxy | Same; time limits allow long answers |

## Order of work

1. Milestone M1: the assistant is built against contract version 0 and deployed internally.
2. Milestone M3: the portfolio adds the proxy route and the widget behind the feature flag, then removes the previous chat integration once the new assistant is live.
3. Contract changes after that follow the order in [contract.md](contract.md#versioning).
