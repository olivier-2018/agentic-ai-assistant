# deploy: containers and compose files

How the assistant is packaged and run, on a development computer and on the server.

**Status:** placeholder. Files arrive from milestone M0 PR 5 (Ollama model settings) and M1 (images and compose files).

| File (planned) | Purpose |
| --- | --- |
| `Dockerfile` | Production image of the API: multi-stage build, non-root user, read-only file system, no secrets |
| `Dockerfile.debug` | Separately named debug image with diagnostic tools; never used in production |
| `compose.dev.yml` | Local development stack, with a fake model by default |
| `compose.vps-like.yml` | Adds CPU and memory limits that mimic the production server |
| `compose.debug.yml` | Temporary override for remote debugging, bound to the loopback interface only |
| Server compose snippet | Joins the shared proxy network, plus a private network shared only by the API and its database |
| `ollama/Modelfile.*` | Per-model Ollama settings, such as the context window |

## Rules

- **No secrets** in any file here or in any image. Secrets come from the environment or Docker secrets at run time.
- **No server details:** the shared network's name, hostnames and addresses come from environment variables, never from tracked files.
- **Images are built by CI, never on the server.** The server pulls a tagged image; rollback redeploys the previous tag.
- The database container publishes **no port** on the production host.
