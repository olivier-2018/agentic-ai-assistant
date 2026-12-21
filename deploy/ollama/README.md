# deploy/ollama: model settings files

One Ollama *Modelfile* per candidate model. Each creates a named variant of a downloaded model with a fixed context window of 4096 tokens: the OpenAI-compatible API cannot set the context window per request, and a larger window costs memory and slows the start of every answer on a CPU.

Generation settings (answer length, temperature, seed) are **not** set here; they are sent with each request, from `.env.example`.

| File | Base model (confirm the exact name when downloading) | Variant name to create |
| --- | --- | --- |
| `Modelfile.llama3.2-3b` | `llama3.2:3b` (reference point) | `bench-llama3.2-3b` |
| `Modelfile.qwen3.5-2b` | `qwen3.5:2b` | `bench-qwen3.5-2b` |
| `Modelfile.granite4.2-3b` | `granite4.2:3b` | `bench-granite4.2-3b` |
| `Modelfile.gemma4-e2b` | `gemma4:e2b-it-qat` (only if memory allows) | `bench-gemma4-e2b` |

Create a variant (the base model must already be downloaded; Ollama runs as a container here). The Modelfile is copied into the container first, because `ollama create` reads it from the container's file system; the variant reuses the downloaded model's files, so it takes almost no extra space:

```sh
docker cp deploy/ollama/Modelfile.qwen3.5-2b ollama:/tmp/Modelfile
docker exec ollama ollama create bench-qwen3.5-2b -f /tmp/Modelfile
```

All variants at once:

```sh
for f in llama3.2-3b qwen3.5-2b granite4.2-3b gemma4-e2b; do
  docker cp "deploy/ollama/Modelfile.$f" ollama:/tmp/Modelfile \
    && docker exec ollama ollama create "bench-$f" -f /tmp/Modelfile
done
```

Then set `BENCH_MODEL=bench-qwen3.5-2b` in `.env`, or pass `--model bench-qwen3.5-2b` for one run. Check each model's licence before use; record it in the model-choice ADR.
