# FinVoice · Portfolio

FinVoice records purchases from the 95-instrument demo catalogue. Use the purchase form to search by name, symbol or ISIN, then select the instrument. Commodity entry supports physical holdings in compatible units. Previously saved holdings, including mutual funds and custom assets, remain available in **Holdings**. Enter the total paid or supply a price per unit and let the server calculate the total. The server validates every purchase and saves it only after confirmation.

Choose English, Hindi, Tamil, Kannada, or Marathi in the header. FinVoice remembers the choice in the browser and uses it for the interface, portfolio display, and voice replies. Tap the mic to ask for a portfolio update, an explanation of recent portfolio moves, or a brief on Indian markets. You can also describe a past purchase to open the purchase form inside the same conversation. Minimize the form to return to the transcript. The mic stays on while you edit, review, and confirm a purchase. You can continue the conversation after saving, or tap **Turn mic off** when you are done. The ADK review agent checks catalogue bond purchases in cloud mode.

Portfolio analysis uses the simulated price dataset and shows its valuation date and coverage. Price changes compare holdings that have prices at both start and end, so purchases during the period are excluded from the reported movement. News is retrieved with Google Search grounding and shown with citations. FinVoice uses public instrument names for the news lookup and labels the portfolio prices as simulated.

Google Cloud mode uses Gemini 3.5 Flash to convert custom instrument names and descriptive text to English before saving and to render that text in the selected language. Instrument codes, financial amounts, and dates retain their standard stored formats. Local mode translates the interface and catalogue labels and accepts custom names and text in English.

## Demo market data

The **Demo market data** panel contains 95 reference instruments with real symbols or ISINs. Use **Record purchase** to start a purchase for the selected instrument or **Download dataset** to export the catalogue and all series as JSON. The app generates the same dataset in local and Cloud Run modes without an external market-data connection.

- The fixed universe contains 50 Nifty 50 equities, 10 Government of India securities, 20 listed corporate bond issues, and 15 commodity benchmarks. The reference snapshot was assembled on 3 December 2026. Reference URLs are included in the export.
- Simulated history covers 3 December 2025 through 2 December 2026. Baseline, risk-on, and risk-off scenarios cover 3 December 2026 through 2 March 2027. All series share a demo weekday calendar that excludes selected holidays. The data has no historical exchange prices or live quotes.
- Price fields are integer paise per quoted unit. Equities and commodities include open, high, low, and close. Bonds include simulated clean prices per ₹100 of face value and annualized yields in basis points. When only a corporate bond’s maturity year is available, the pricing model uses a midyear date and annual coupons as assumptions.
- Estimated holding values use the last eligible history mark. Corporate bonds require the face value per bond, and physical commodities require a compatible unit. Commodity marks are benchmarks. Commodity ETFs, expiry-specific futures, and mutual funds have no demo valuation. The dashboard’s estimated price P&L uses priced holdings and excludes coupon and dividend cash flows. Its allocation chart uses purchase cost.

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

### Enable Gemini Live locally

Use a Google Cloud project with billing and access to Gemini Live and Google Search grounding. Sign in with Application Default Credentials, then start FinVoice on loopback with voice enabled. This mode keeps portfolio storage in SQLite and uses the configured Google Cloud project for audio and search.

```sh
.venv/bin/pip install -r requirements-gcp.txt
gcloud auth application-default login
FINVOICE_LOCAL_VOICE=1 GOOGLE_CLOUD_PROJECT=YOUR_PROJECT_ID \
  .venv/bin/uvicorn finvoice.api:app --host 127.0.0.1 --port 8000
```

Open [local FinVoice](http://127.0.0.1:8000), select the mic, and grant microphone access in the browser. Try “How’s my portfolio doing?”, “Why did it go down?”, and “What’s happening in Indian markets today?” The local Gemini Live region defaults to Mumbai and can be set through `FINVOICE_LIVE_REGION`.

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

Deploy the updated bond-review agent before deploying this version to Cloud Run. The agent and API must use the same instrument catalogue. For authenticated cloud testing outside the container, install `requirements-gcp.txt`, set the variables above, and configure Application Default Credentials. Use a secure origin such as localhost or HTTPS for microphone access.

The broker sandbox is a later feature. This flow logs purchases the investor has already made.
