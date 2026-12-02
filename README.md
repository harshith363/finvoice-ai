# FinVoice · Portfolio

FinVoice records purchases of government bonds, corporate bonds, equities, commodities, and mutual funds. Enter a recognizable name for the instrument. Optional details, such as a bond's maturity date or a fund's plan, can be recorded during entry or added later from **Details** in the holdings list. Enter the total paid or supply a price per unit and let the server calculate the total. The server validates every purchase and saves it only after confirmation. The dashboard shows holdings and asset allocation based on recorded purchase costs.

In Google Cloud mode, tap the mic once and speak in Indian English, Hindi, Tamil, Kannada, or Marathi. Gemini Live detects the language, asks for missing details, and asks whether to show the transcript. You can interrupt the reply or continue with another turn while the mic is on. Choose a specific language to set the reply language manually. Edit the purchase details or select **Review purchase** to turn off the mic. The ADK review agent checks catalogue bond purchases in cloud mode.

## Hosted hackathon demo

The demo runs in `gemini-hackathon-516509` in Mumbai (`asia-south1`). Cloud Run handles Firebase sign-in, forwards audio to Gemini 3.8 Live, calls the ADK review agent on Agent Runtime, and commits confirmed holdings to Firestore. The Cloud Run service has zero minimum instances and a two-instance limit. [Open FinVoice](https://finvoice-275111934391.asia-south1.run.app)

Sign in with an email/password account created by a project administrator. Account creation is managed through Firebase. The Gemini Enterprise workspace is optional for this Cloud Run deployment. [Manage Firebase users](https://console.firebase.google.com/project/gemini-hackathon-516509/authentication/users)

## Local mode

Local mode uses a demo identity, the same instrument catalogue, deterministic validation, and SQLite. Complete the form manually to exercise preview, confirmation, and persistence without Google Cloud credentials.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
npm ci
npm run build
.venv/bin/uvicorn finvoice.api:app
```

Open [FinVoice locally](http://127.0.0.1:8000). For frontend changes, run `npm run dev` in a second terminal and use the Vite URL. `FINVOICE_DB` overrides the local SQLite path.

## Google Cloud mode

1. Use the hackathon project with the required Gemini model access and billing. Create a Firestore Native database and enable email/password sign-in in Firebase Authentication. Create a demo user and get the Firebase web API key. Keep Firestore client access disabled because FastAPI owns data access. [Firebase email authentication](https://firebase.google.com/docs/auth/web/password-auth) · [Firestore security rules](https://firebase.google.com/docs/firestore/security/get-started)
2. From the repository root, deploy the agent with `.venv/bin/python -m finvoice.deploy_agent --project PROJECT_ID --staging-bucket gs://STAGING_BUCKET`. The review agent uses Gemini 3.5 Flash, which supports Mumbai, and the voice layer uses Gemini 3.8 Live. Set `FINVOICE_AGENT_RESOURCE` to the printed resource name. Projects with a Gemini Enterprise app can also register that resource in the workspace. [Deploy an ADK agent](https://docs.cloud.google.com/gemini-enterprise-agent-platform/build/runtime/quickstart-adk) · [Gemini 3.5 Flash regions](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/3-5-flash) · [Register in Gemini Enterprise](https://docs.cloud.google.com/gemini/enterprise/docs/register-and-manage-an-adk-agent)
3. Deploy the Dockerfile to Cloud Run with a service account that can access Firestore, call Gemini Live, and query the deployed Agent Runtime. Start with zero minimum instances. Cloud Run needs public HTTPS access for the investor-facing app, and FastAPI verifies Firebase ID tokens on workflow routes. Use Cloud Run’s service identity for Google Cloud calls. [Cloud Run source deployment](https://docs.cloud.google.com/run/docs/deploying-source-code) · [Cloud Run service identity](https://docs.cloud.google.com/run/docs/securing/service-identity)

| Environment variable | Value |
| --- | --- |
| `FINVOICE_MODE` | `gcp` in the Cloud Run image |
| `GOOGLE_CLOUD_PROJECT` | The hackathon project ID |
| `FIREBASE_WEB_API_KEY` | The Firebase project's web API key |
| `FINVOICE_AGENT_RESOURCE` | The deployed `projects/.../locations/.../reasoningEngines/...` resource |
| `FINVOICE_LIVE_REGION` | `asia-south1` by default |

For authenticated cloud testing outside the container, install `requirements-gcp.txt`, set the variables above, and configure Application Default Credentials. Use a secure origin such as localhost or HTTPS for microphone access.

The broker sandbox is a later feature. This flow logs purchases the investor has already made.
