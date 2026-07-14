# Book Video Studio (YouTube Book Audiobook Agent)

Autonomous AI agent that turns a **book title** or **PDF** into a **YouTube-ready audiobook video**: chapter-wise script → voice → cinematic edit → captions → thumbnail → SEO → optional upload.

**Live demo:** https://youtu.be/CwU0AdF7qfc

## What it does

- Detects PDF chapters and narrates a full audiobook-style walkthrough (not a short tip summary)
- Multi-LLM support: Ollama, Gemini, Groq, OpenRouter, xAI (auto failover)
- Offline Piper TTS (English + Hindi voices)
- Dark cinematic video: slow zoom, vignette, ambient bed, large captions
- **Checkpoint resume** — saves script progress after each chapter batch; continue later if free API quota hits
- Upload modes: save locally, upload full video, or cut into parts as a series
- Web UI + CLI with SQLite job persistence

## Quick start

### Requirements

- Python 3.12+
- [FFmpeg](https://ffmpeg.org/) on PATH
- [Piper](https://github.com/rhasspy/piper) + at least one voice model under `models/`
- Optional: LLM API keys (Gemini / Groq) and YouTube OAuth secrets

### Install

```powershell
cd Youtube_audio_book
python -m venv .venv
.\.venv\Scripts\pip install -e ".[dev]"
copy .env.example .env
# Edit .env with your API keys (never commit .env)
```

Download a Piper voice, e.g. `en_US-lessac-medium.onnx` + `.onnx.json` into `models/`.

### Run web UI

```powershell
.\.venv\Scripts\youtube-book-agent.exe serve
```

Open http://127.0.0.1:7860 — upload a PDF or enter a title, pick voice/LLM, start job.

### CLI

```powershell
.\.venv\Scripts\youtube-book-agent.exe run --title "Atomic Habits"
.\.venv\Scripts\youtube-book-agent.exe resume --job-id <id>
```

## Architecture

Clean layered design:

- `domain/` — entities, job stages, value objects
- `application/` — pipeline orchestrator, artifacts
- `infrastructure/` — LLM, TTS, FFmpeg, YouTube, SQLite
- `interfaces/` — FastAPI web UI, CLI

## Hackathon / demo links

| | |
|---|---|
| **Demo video** | https://youtu.be/CwU0AdF7qfc |
| **GitHub** | https://github.com/Amantrubleshooter/youtube-book-agent |
| **Author** | [Aman Shivhare](https://github.com/Amantrubleshooter) |

## License

MIT
