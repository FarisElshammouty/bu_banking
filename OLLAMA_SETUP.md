# Ollama setup — local LLM for the ChaseGuard chatbot

The AI assistant uses **Llama 3.1 8B** running locally via **Ollama**.
No API key, no cloud calls, no recurring cost. If Ollama isn't
running, the chatbot silently falls back to its built-in heuristic
matcher — the chat never breaks.

## One-time install

### 1. Download Ollama

- **macOS / Windows**: https://ollama.com/download → installer pkg
- **Linux**: `curl -fsSL https://ollama.com/install.sh | sh`

After install, the daemon auto-starts on macOS and Windows.
On Linux you may need `ollama serve` (or set up the systemd unit).

Default port: `localhost:11434`.

### 2. Pull the model

```bash
ollama pull llama3.1:8b
```

This downloads ~4.7 GB. Takes 5-15 min on a normal home connection.

### 3. Verify it works

```bash
curl http://localhost:11434/api/chat -d '{
  "model": "llama3.1:8b",
  "messages": [{"role":"user","content":"Say hello in 3 words"}],
  "stream": false
}'
```

You should get a JSON envelope back with `message.content`.

## ChaseGuard configuration

Defaults work out of the box — no env vars needed if Ollama is on
`localhost:11434` with the `llama3.1:8b` model. To override:

```bash
# In .env or environment
OLLAMA_URL=http://localhost:11434
OLLAMA_MODEL=llama3.1:8b
OLLAMA_TIMEOUT_SECONDS=30
```

## Switching to a different model

Any model in the Ollama catalogue works — just `ollama pull <name>`
and update `OLLAMA_MODEL`. Some good options:

| Model | Size | Speed (M-series Mac) | Quality |
|-------|------|----------------------|---------|
| `llama3.1:8b`        | 4.7 GB | ~3-5 s/reply  | Excellent (default) |
| `llama3.2:3b`        | 2.0 GB | ~1-2 s/reply  | Good — great for older laptops |
| `mistral:7b`         | 4.1 GB | ~2-4 s/reply  | Excellent |
| `qwen2.5:7b`         | 4.4 GB | ~2-4 s/reply  | Excellent at JSON output |
| `phi3:mini` (3.8b)   | 2.2 GB | ~1-2 s/reply  | Fast, decent |

For a JPMorgan demo on a typical laptop, `llama3.1:8b` is the sweet
spot. If your machine struggles, drop to `llama3.2:3b`.

## Troubleshooting

### "Ollama is not running locally" in the chatbot

```bash
# Mac/Windows: app should already be running. Check menu bar.
# Linux:
ollama serve
```

The chatbot keeps working — falls back to local heuristic — so this
is not blocking, but you'll see "📚 local heuristic" under each bot
message instead of "✨ Llama 3.1 · local".

### Slow responses

Ollama uses CPU by default. On a Mac with Apple silicon it auto-uses
the Metal GPU. On Windows, install CUDA drivers if you have an Nvidia
card — Ollama auto-detects.

If still slow, drop to a smaller model: `ollama pull llama3.2:3b` and
`export OLLAMA_MODEL=llama3.2:3b`.

### Model returns garbage / non-JSON

Llama 3.1 follows the `format: json` constraint we send reliably.
If you swap to a different model and JSON breaks, try `qwen2.5:7b` —
it's the most JSON-disciplined small model in the catalogue.

## Architecture

```
Browser (React)
    │ POST /api/v1/chatbot/ask/  {"message": "what's my balance?"}
    ▼
Django (chatbot app)
    │ build system prompt with: user role + routes + their account data
    │ POST http://localhost:11434/api/chat  {model, messages, format: json}
    ▼
Ollama daemon
    │ runs Llama 3.1 8B on CPU/GPU
    ▼
Returns JSON: {"reply": "...", "route": "/accounts", "ctaLabel": "..."}
    │
    ▼
Django returns to React, which renders the bubble + CTA button.

If Ollama is down at any step:
    • Django catches ConnectionError → returns 503
    • React reads via=fallback_required → falls back to heuristic matcher
    • User sees "📚 local heuristic" instead of "✨ Llama 3.1"
    • No error, no broken UX.
```
