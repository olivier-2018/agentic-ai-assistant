# packages/widget: the chat widget

`<assistant-chat>`: a framework-agnostic Web Component (Shadow DOM, styled through CSS variables) that any website can embed, plus a thin React wrapper for React sites such as the portfolio.

**Status:** placeholder. Built in milestone M3, together with the portfolio integration. No JavaScript libraries are added until then.

**Licence:** MIT ([LICENSE](LICENSE)), unlike the server (AGPL-3.0-only): any website may embed the widget without obligations. Commercial integration help and custom work: [LICENSING.md](../../LICENSING.md#commercial-services).

## What it will do

- Show the recording notice, and in standalone mode require acknowledgement before the first message.
- Send messages and display the streamed answer (Server-Sent Events), with a way to stop it.
- Keep only the opaque session id in the browser (`localStorage` in standalone mode, `sessionStorage` when embedded) and reload the history from the server.
- Show "busy", "session ended" and "offline" states from the API's replies.

## Must not

- Render model output as raw HTML. Output is sanitized text or Markdown; links must use `https`; images from model output are never loaded.
- Put the session id in a URL, or store anything else about the conversation in the browser.
- Need `'unsafe-inline'` styles: it must work under a strict content security policy.
- Hold any key or secret.

See [docs/contract.md](../../docs/contract.md) and [docs/portfolio-integration.md](../../docs/portfolio-integration.md).
