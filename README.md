<div align="center">

<img src="docs/logo.png" alt="Frame Crunchbox logo" width="88" />

# Frame Crunchbox

**Download videos and playlists in the format and quality you choose.**

![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-19-20232A?logo=react&logoColor=61DAFB)
![Vite](https://img.shields.io/badge/Vite-8-646CFF?logo=vite&logoColor=white)
![FFmpeg](https://img.shields.io/badge/FFmpeg-media-007808?logo=ffmpeg&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white)

[Live site](https://framecrunchbox.vercel.app) · [Getting started](#getting-started) · [Desktop app](#desktop-app) · [API](#api) · [Deployment](#deployment)

<img src="docs/screenshot.png" alt="Frame Crunchbox home page" width="860" />

</div>

## Overview

Frame Crunchbox is a web and Windows desktop app for saving online videos. Paste a link, pick a quality, and the file is saved to your device. It has no accounts and no database, and the server deletes its temporary files after each download.

> [!IMPORTANT]
> YouTube blocks most cloud servers, so many YouTube links fail on the live site with a "bot verification" message. For YouTube, use the [desktop app](#desktop-app) or [run it locally](#getting-started). Both use your own internet connection.

## Features

| | |
|---|---|
| **Video** | MP4 or WebM, in the resolutions the source offers, up to 4K |
| **Audio** | MP3 (192 kbps), M4A, or the original audio stream |
| **Playlists** | Lists up to 50 items, then downloads them one by one or as a queue |
| **Progress** | Shows percentage, speed and time left |
| **Retries** | Starts a new session when YouTube refuses a download |
| **Safety** | Blocks links to private networks and cleans file names |

## How it works

```mermaid
flowchart LR
    User([User])

    subgraph Client
        Web["Web app<br/>React + Vite"]
        Desktop["Desktop app<br/>Windows .exe"]
    end

    subgraph Server["FastAPI backend"]
        Check["URL validation"]
        Info["Info and playlist"]
        Download["Download"]
        Progress["Progress"]
    end

    subgraph Media["Media tools"]
        YTDLP["yt-dlp"]
        FFmpeg["FFmpeg"]
        Temp[("Temporary files")]
    end

    Source[("Video site")]

    User --> Web & Desktop
    Web & Desktop --> Check
    Web & Desktop -. polls .-> Progress
    Check --> Info & Download
    Info & Download --> YTDLP
    YTDLP <--> Source
    YTDLP --> FFmpeg --> Temp
    Temp -- file stream --> Client

    classDef red fill:#E53935,stroke:#171717,color:#fff
    classDef blue fill:#2457D6,stroke:#171717,color:#fff
    classDef yellow fill:#E9B949,stroke:#171717,color:#171717
    class Web,Desktop red
    class Check,Info,Download,Progress blue
    class YTDLP,FFmpeg,Temp yellow
```

The desktop app contains its own copy of the backend, so nothing passes through a hosted server.

<details>
<summary><b>What happens during a download</b></summary>

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant App as Web or desktop app
    participant API as FastAPI
    participant DL as yt-dlp + FFmpeg

    User->>App: Paste link
    App->>API: POST /api/info
    API->>API: Validate URL
    API->>DL: Read video details
    DL-->>App: Title, thumbnail, qualities
    User->>App: Choose quality and download
    App->>API: POST /api/download

    par Prepare the file
        API->>DL: Download and merge
        opt YouTube returns 403
            DL->>DL: Retry with a new session (4 attempts in total)
        end
    and Show progress
        loop Until the file is ready
            App->>API: GET /api/progress/{job_id}
            API-->>App: Percent, speed, time left
        end
    end

    API-->>App: Stream the file
    App-->>User: Save to Downloads
    API->>API: Delete temporary files
```

</details>

<details>
<summary><b>Download states</b></summary>

```mermaid
stateDiagram-v2
    direction LR
    [*] --> Preparing
    Preparing --> Downloading
    Downloading --> Merging
    Downloading --> Preparing: refused, retry
    Merging --> Saving
    Saving --> Complete
    Preparing --> Failed
    Downloading --> Failed
    Complete --> [*]
    Failed --> [*]
```

</details>

## Getting started

**You need:** [Python 3.11](https://www.python.org/downloads/), [Node.js 22](https://nodejs.org/), and [FFmpeg](https://ffmpeg.org/download.html) (`ffmpeg` and `ffprobe` on your `PATH`).

```powershell
git clone https://github.com/ayushshaury/Frame-Crunchbox.git
cd Frame-Crunchbox
```

**1. Start the backend**

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

**2. Start the frontend** in a second terminal

```powershell
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173**.

## Desktop app

The desktop app is a single `.exe` with Python, FFmpeg and the web page inside. People who use it need only Windows and Microsoft Edge.

To build it, install the frontend packages first (`npm install` in `frontend`), then run this from the project folder:

```powershell
pip install pyinstaller fastapi uvicorn pydantic-settings yt-dlp
python desktop\build.py
```

The result is `desktop\build\out\Frame_Crunchbox.exe`. Rebuild it from time to time, because video sites change and `yt-dlp` needs to keep up.

## API

Interactive documentation is available at `/docs` while the backend is running.

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/health` | Status of the server and its tools |
| `POST` | `/api/info` | Title, thumbnail, duration and qualities of a video |
| `POST` | `/api/playlist` | Items in a playlist (first 50) |
| `POST` | `/api/download` | Prepares the file and streams it back |
| `GET` | `/api/progress/{job_id}` | Progress of a running download |

<details>
<summary><b>Example: download a video</b></summary>

```http
POST /api/download
Content-Type: application/json

{
  "url": "https://www.youtube.com/watch?v=VIDEO_ID",
  "mode": "video",
  "container": "mp4",
  "quality": "1080p",
  "job_id": "my-download-1"
}
```

| Field | Values |
|---|---|
| `mode` | `video`, `audio` |
| `container` | `mp4`, `webm` (video only) |
| `quality` | `best` (prefers up to 1080p), or a height such as `2160p`, `1080p`, `720p` |
| `audio_format` | `mp3`, `m4a`, `best` (audio only) |
| `job_id` | Optional: letters, numbers, `-` and `_`, up to 64 characters |

</details>

## Configuration

| Variable | Where | Default | Purpose |
|---|---|---|---|
| `VITE_API_URL` | Frontend | `http://127.0.0.1:8000` | Address of the backend |
| `FRONTEND_ORIGIN` | Backend | `http://localhost:5173` | Website allowed to call the backend |
| `MAX_CONCURRENT_DOWNLOADS` | Backend | `1` | Downloads allowed at the same time |
| `TEMP_DIR` | Backend | System-dependent | Folder for temporary files |
| `ENABLE_DEBUG_ENDPOINT` | Backend | `false` | Turns on `/api/debug`; keep off in production |

Templates: [`backend/.env.example`](backend/.env.example) and [`frontend/.env.example`](frontend/.env.example).

## Deployment

| Part | Host | Root directory | Required setting |
|---|---|---|---|
| Frontend | Vercel (Vite) | `frontend` | `VITE_API_URL` = your backend address |
| Backend | Render (Docker) | `backend` | `FRONTEND_ORIGIN` = your website address |

Set the backend health check path to `/api/health`.

## Project structure

```text
Frame-Crunchbox/
├── backend/
│   ├── app/
│   │   ├── routes/          API endpoints
│   │   ├── services/        yt-dlp and token services
│   │   └── utils/           URL checks and cleanup
│   ├── tests/
│   ├── yt_dlp_plugins/      Third-party yt-dlp plugin
│   └── Dockerfile
├── frontend/
│   └── src/
│       ├── components/      Interface
│       └── services/        API client
├── desktop/                 Windows app and build script
└── docs/                    README images
```

## Testing

```powershell
cd backend
pytest
```

## Responsible use

Download only content that you own or have permission to save, and follow the terms of the site it comes from. Frame Crunchbox does not remove DRM.

## Acknowledgements

Built with [yt-dlp](https://github.com/yt-dlp/yt-dlp), [FFmpeg](https://ffmpeg.org/), [FastAPI](https://fastapi.tiangolo.com/), [React](https://react.dev/) and [Lucide](https://lucide.dev/). The bundled token plugin comes from [bgutil-ytdlp-pot-provider-rs](https://github.com/jim60105/bgutil-ytdlp-pot-provider-rs).

## Copyright

Copyright © 2026 Ayush Shaurya. All rights reserved.

The source code is published for viewing. Please ask for permission before copying, changing or redistributing it. Third-party components remain under their own licenses.
