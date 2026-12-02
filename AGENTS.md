# Repository Guidelines

## Project Structure

FinVoice is a voice-first bond-entry prototype. `finvoice/api.py` defines the FastAPI routes, `bonds.py` validates purchases, and `store.py` implements SQLite and Firestore persistence. `cloud.py` connects Gemini Live and Agent Runtime. `agent.py` defines the ADK review agent, and `deploy_agent.py` deploys it.

`web/main.jsx` contains the React interface, `web/audio.js` and `web/pcm-worklet.js` handle audio, and `web/style.css` holds styles. Vite builds from `index.html` into `dist/`. Read `README.md` for setup, `FINVOICE_PROTOTYPE.md` for feature scope, and `FINVOICE_GCP_INTEGRATIONS.md` for cloud architecture.

## Build and Run

- `python3 -m venv .venv` and `.venv/bin/pip install -r requirements.txt` set up the local backend. Use `requirements-gcp.txt` for cloud integrations.
- `npm ci` installs the locked frontend dependencies. `npm run build` builds the frontend for FastAPI to serve.
- `.venv/bin/uvicorn finvoice.api:app` starts the app at `127.0.0.1:8000`. Run `npm run dev` in a second terminal for Vite hot reload and API proxying.

## Coding Style

Use four spaces and `snake_case` for Python. Use two spaces, `camelCase`, and PascalCase React component names in the frontend. Follow adjacent code for quotes and layout. No formatter or linter is configured. Validate purchases on the server, store amounts as integer paise, and preserve the explicit confirmation step and duplicate protection.

## Testing

There is no committed test suite or coverage threshold. Run `npm run build`, `.venv/bin/pip check`, and `.venv/bin/python -m compileall -q finvoice`. In local mode, preview a bond purchase, edit it, confirm the revised preview, and reload to verify persistence. For cloud changes, use synthetic data and check sign-in, Kannada voice entry, agent review, and Firestore confirmation. Name new backend tests `tests/test_<feature>.py` and document their run command.

## Commits and Pull Requests

Use short imperative commit subjects such as `Validate bond purchase dates`. In PRs, summarize the change, list verification steps, link related issues when available, and include a screenshot for visible UI changes. Keep credentials, local databases, and generated build files out of Git and deployment uploads.
