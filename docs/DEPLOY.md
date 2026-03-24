# Deploy

## Overview

- Frontend: Vercel
- Backend: Render
- File storage: Cloudflare R2

`workspace/projects` is now treated as a local cache and working directory. Source videos, music, timelines, and outputs can be restored from R2 when the backend restarts.

## 1. Cloudflare R2

Create one bucket and prepare:

- `R2_BUCKET`
- `R2_ENDPOINT_URL`
- `R2_ACCESS_KEY_ID`
- `R2_SECRET_ACCESS_KEY`

Optional:

- `R2_PUBLIC_BASE_URL`

## 2. Backend on Render

Use the root `Dockerfile` and set these environment variables:

- `PORT=8000`
- `PROJECTS_ROOT=workspace/projects`
- `ALLOWED_ORIGINS=https://<your-frontend>.vercel.app`
- `R2_BUCKET`
- `R2_ENDPOINT_URL`
- `R2_ACCESS_KEY_ID`
- `R2_SECRET_ACCESS_KEY`
- `R2_REGION=auto`
- `R2_PUBLIC_BASE_URL` if you want a public base URL

Health check:

- `/health`

## 3. Frontend on Vercel

Deploy the `frontend` directory as the Vercel project root.

Environment variable:

- `NEXT_PUBLIC_API_BASE_URL=https://<your-render-backend>.onrender.com`

## Notes

- Backend still writes temporary working files locally during analysis and export.
- Project state and uploaded/output artifacts are synced to R2.
- If a local cache file is missing, the backend restores it from R2 on demand.
