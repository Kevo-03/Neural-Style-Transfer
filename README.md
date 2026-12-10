# Neural Style Transfer (NST) Web Application

A full-stack, AI-powered web application that allows users to apply neural style transfer to their images. It consists of a robust Next.js frontend and a scalable FastAPI backend that delegates heavy machine learning processing to Celery workers. 

**Live Application:** [https://www.neuralart.app/](https://www.neuralart.app/)

<div align="center">

[![Next.js](https://img.shields.io/badge/next.js-000000?style=for-the-badge&logo=nextdotjs&logoColor=white)](https://nextjs.org/)
[![React](https://img.shields.io/badge/react-%2320232a.svg?style=for-the-badge&logo=react&logoColor=%2361DAFB)](https://react.dev/)
[![TailwindCSS](https://img.shields.io/badge/tailwindcss-%2338B2AC.svg?style=for-the-badge&logo=tailwind-css&logoColor=white)](https://tailwindcss.com/)
[![TypeScript](https://img.shields.io/badge/typescript-%23007ACC.svg?style=for-the-badge&logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-005571?style=for-the-badge&logo=fastapi)](https://fastapi.tiangolo.com/)
[![Python](https://img.shields.io/badge/python-3670A0?style=for-the-badge&logo=python&logoColor=ffdd54)](https://www.python.org/)
[![PostgreSQL](https://img.shields.io/badge/postgresql-%23316192.svg?style=for-the-badge&logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Redis](https://img.shields.io/badge/redis-%23DD0031.svg?style=for-the-badge&logo=redis&logoColor=white)](https://redis.io/)
[![Docker](https://img.shields.io/badge/docker-%230db7ed.svg?style=for-the-badge&logo=docker&logoColor=white)](https://www.docker.com/)

</div>

## Tech Stack

### Frontend
- **Framework:** [Next.js 16](https://nextjs.org/) (App Router)
- **Library:** [React 19](https://react.dev/)
- **Styling:** [Tailwind CSS v4](https://tailwindcss.com/)
- **Language:** TypeScript
- **Package Manager:** pnpm

### Backend
- **API Framework:** [FastAPI](https://fastapi.tiangolo.com/)
- **Machine Learning:** [ONNX Runtime](https://onnxruntime.ai/) running Google Magenta's arbitrary image stylization model (converted from TensorFlow, ~300 MB peak RAM)
- **Task Queue:** Celery with Redis broker
- **Database:** PostgreSQL (with SQLModel for ORM)
- **Authentication:** PyJWT, Argon2 (Password Hashing)

### Infrastructure
- ** Docker & Docker Compose (Containerization)
- ** Nginx (Reverse Proxy & Max Body Size configuration for large uploads)
- ** Local disk storage for uploads and results (shared Docker volume), served via signed, expiring URLs

## Features
- **Neural Style Transfer:** Process content images with style images using pre-trained deep learning models.
- **Asynchronous Processing:** Heavy ML tasks run in the background using Celery workers, ensuring the API stays fast and responsive.
- **Authentication System:** Secure JWT-based user authentication and authorization.
- **Database Persistence:** Stores user details and job statuses securely in PostgreSQL.

## Getting Started

### Prerequisites
- Docker and Docker Compose
- Node.js (v20+)
- pnpm

### Environment Variables

Before running the application, you need to configure the environment variables for both the backend and frontend.

#### Backend
Create a `.env` file in the `backend/` directory with the following variables:

```env
# Authentication
SECRET_KEY=
ALGORITHM=
ACCESS_TOKEN_EXPIRE_MINUTES=

# CORS / Frontend connection
FRONTEND_URL=

# PostgreSQL Database Configuration
POSTGRES_USER=
POSTGRES_PASSWORD=
POSTGRES_DB=
DATABASE_URL=

# Redis Broker Configuration
REDIS_URL=

# Local file storage (all optional)
# Directory for uploads and generated images. The API and the Celery worker
# must share it. docker-compose sets it to /app/media on a shared volume.
STORAGE_DIR=media
# Public URL of the API, used to build image links (e.g. https://api.example.com).
# Leave unset to derive it from the incoming request.
PUBLIC_API_URL=
# How long signed image links stay valid, in seconds.
FILE_URL_EXPIRE_SECONDS=3600
# Anonymous ("try it") results are deleted after this many hours.
PUBLIC_FILE_TTL_HOURS=24
```

No cloud storage account is needed: images are stored on the local disk of whichever machine runs the backend.

#### Frontend
Create a `.env.local` file in the `frontend/` directory with the following variables:

```env
# URL where your FastAPI backend is running
NEXT_PUBLIC_API_URL=
# Set to true to enable generating, login, etc. When unset, the site shows a
# "service unavailable" banner and disables every action that calls the API.
NEXT_PUBLIC_BACKEND_AVAILABLE=true
```

### Running the Application

#### 1. Start the Backend (API, Database, Redis, Celery Worker)
The backend is fully dockerized for easy setup. First, navigate to the backend directory:
```bash
cd backend
```
Create a `.env` file from any example templates provided, or ensure you have valid POSTGRES and API configuration variables. Then, build and start the containers:
```bash
docker-compose up --build
```
The Docker build downloads the style transfer model (~93 MB, checksum-verified) automatically.

This will start:
- FastAPI Web Server on `http://localhost:8000`
- PostgreSQL Database (`nst_db`)
- Redis Broker (`nst_redis`)
- Celery Task Worker (`nst_worker`)

*You can check the API documentation by visiting `http://localhost:8000/docs` once running.*

> **Running the backend outside Docker** (or with the dev `docker-compose.override.yml`, which mounts your local folder over the image): download the model once with
> ```bash
> python ml_engine/download_model.py
> ```
> Tests: `TESTING=1 PYTHONPATH=. pytest` (from `backend/`).

> **Port 5432 already in use?** Set `POSTGRES_HOST_PORT=5433` (or any free port) in `backend/.env`, and use the same port in `DATABASE_URL` for running Alembic from your machine.

#### Checking memory usage
To see how much RAM the stack uses while generating images (useful for sizing a server), run this from the repo root while the containers are up:
```bash
python3 backend/scripts/memwatch.py
```
It samples every container 10 times a second, shows usage live, and prints each container's peak when you press Ctrl+C. For reference, the whole stack peaks at about 500 MB, and jobs are processed one at a time.

#### 2. Start the Frontend
In a new terminal, navigate to the frontend directory:
```bash
cd frontend
```
Install the dependencies:
```bash
pnpm install
```
Start the Next.js development server:
```bash
pnpm dev
```
The frontend will become available at `http://localhost:3000`.

## Project Structure

```
NST/
├── backend/
│   ├── app/                # FastAPI application (routers, auth, db models)
│   ├── ml_engine/          # Style transfer engine (ONNX Runtime), model download & conversion scripts
│   ├── celery_worker.py    # Celery worker configuration
│   ├── docker-compose.yml  # Container orchestration
│   ├── requirements.txt    # Python dependencies
│   └── Dockerfile          # Backend build instructions
└── frontend/
    ├── src/                # Next.js Source (components, app layout)
    ├── public/             # Static assets
    ├── package.json        # Node dependencies and scripts
    └── tailwind.config.ts  # Tailwind specifications
```

## Model & License

The application code is released under the [MIT License](LICENSE).

Style transfer uses Google Magenta's [`arbitrary-image-stylization-v1-256`](https://www.kaggle.com/models/google/arbitrary-image-stylization-v1) model (Apache 2.0), converted to ONNX with weights unchanged. See [`backend/ml_engine/MODEL_NOTICE.md`](backend/ml_engine/MODEL_NOTICE.md) for attribution and details, and [`convert_to_onnx.py`](backend/ml_engine/convert_to_onnx.py) to reproduce the conversion yourself. This project is not affiliated with Google.
