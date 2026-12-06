# FinVoice · Portfolio

FinVoice records purchases from the demo catalogue. Use the purchase form to search by name, symbol or ISIN, then select the instrument. Commodity entry supports physical holdings in compatible units. The three Direct Growth mutual fund schemes accept fractional units. Previously saved holdings remain available in **Holdings**. Enter the total paid or supply a price per unit and let the server calculate the total. The server validates every purchase and saves it after confirmation.

Choose English, Hindi, Tamil, Kannada, or Marathi in the header to set the website language. FinVoice remembers that choice in the browser. Each mic session starts in English. If you speak another supported language, FinVoice asks whether to switch its spoken replies and transcript before answering your request. Say yes or no to continue in the chosen mic language. Tap the mic to ask about your portfolio or the markets. You can also describe a past purchase to open its form during the conversation. Minimize the form to return to the transcript, or tap **Turn mic off** when you are done. The ADK review agent checks catalogue bond purchases in cloud mode.

Portfolio analysis shows the valuation dates, sources and coverage. Price changes compare holdings that have consistent price sources at both ends of the period. News is retrieved with Google Search grounding for public instrument names and shown with citations.

Google Cloud mode uses Gemini 3.5 Flash to convert custom instrument names and descriptive text to English before saving and to render that text in the selected language. Instrument codes, financial amounts, and dates retain their standard stored formats. Local mode translates the interface and catalogue labels and accepts custom names and text in English.

## Portfolio planning and trading

- **Review portfolio** uses the versioned FinVoice demo investment policy. Findings include the valuation date, missing marks and the policy sources. Ask the mic to “Review my portfolio using the investment policy” to open the same report. The ADK deployment also supports “Review the demo portfolio” using seeded holdings. [CFA Institute portfolio planning and construction](https://www.cfainstitute.org/insights/professional-learning/refresher-readings/2026/basics-of-portfolio-planning-and-construction)
- **Plan** uses the goal deadline, chosen risk tolerance, access needs, and investor loss capacity. Each instrument has an illustrative annual rate and a lower scenario. The calculator compounds earmarked savings and end-of-period contributions before taxes and fees and keeps the zero-growth comparison available. The portfolio check flags holdings above the goal's risk filter, bonds maturing after the deadline, and positions with insufficient data. Try “Explain my personalized plan for education” with voice enabled.
- **Trade** links to brokers for listed stocks and commodity ETFs, to RBI Retail Direct for government securities, and to bond trading information for corporate issues. Enter completed transactions and confirm to update your holdings and trade history. Physical commodities can be recorded directly. Sales consume the oldest eligible lots first. The Trade page records completed transactions. Orders execute on the external platforms.
- In a voice-enabled trade or purchase ticket, ask “What’s the current price?” FinVoice reads the latest published NSE close or AMFI NAV with its date and fills the editable unit price. A trade with a quantity also gets a calculated total that you can adjust for fees. Assets without a published price keep their existing amounts.
- **Bond holdings** show coupon rates, annual interest and, when full terms are available, accrued interest, the next payment and estimated remaining coupons. Record known payments under **Confirmed coupons received**. The plan uses recorded bond purchase costs for allocation calculations.

## Demo market data

The **Demo market data** panel contains 100 reference instruments. Use **Record purchase** to log a holding or **Download dataset** to export the series and provenance.

- The catalogue contains 50 equities, 10 Government of India securities, 20 listed corporate bond issues, 15 commodity benchmarks, two commodity ETFs and three AMFI schemes.
- Simulated history covers 3 December 2025 through 2 December 2026. The older synthetic series scales to its first published close, and forward scenarios re-anchor to the latest matched observation on every refresh. Published closes, NAVs and completed trade entries retain their recorded values. FinVoice retains the most recent 90 downloaded observations per instrument.
- **Market briefing** combines marked portfolio performance, official Nifty 50 daily closes, separately sourced market and holding headlines, and their citations. The page and voice share the same report. Ask for “market headlines only” for the short format. [NSE Indices historical data](https://www.niftyindices.com/reports/historical-data)
- Price fields are integer paise per quoted unit. Equities, commodity benchmarks and commodity ETFs include open, high, low, and close. Bonds display coupon terms, with amounts and dates calculated from the available terms.
- Price-based holding details show up to 90 dated values since purchase. Fund values use exact published NAV precision when available. Corporate bond income requires face value, and physical commodities require compatible units. The daily feeds cover listed equities, commodity ETFs and the three supported AMFI schemes. Physical commodity marks are simulated. The dashboard shows price P&L for priced assets, and its allocation chart uses purchase cost.

### Daily refresh

The local server checks for new NSE equity closes and AMFI NAVs daily at **11:30 p.m. IST** while it runs. If it starts later the same day, it catches up on the missed check. Set `FINVOICE_MARKET_REFRESH_TIME` to an India-local time such as `23:30`. Set `FINVOICE_MARKET_AUTO_REFRESH=0` to disable the local loop. Run a manual refresh with `.venv/bin/python -m finvoice.market_refresh`. If a source is unavailable, the app retains its last successful marks and dates. [NSE daily reports](https://www.nseindia.com/all-reports) · [AMFI NAV downloads](https://www.amfiindia.com/net-asset-value/nav-download)

For Cloud Run, use the application image to run a **Cloud Run Job** with command `python` and arguments `-m,finvoice.market_refresh`. Set `FINVOICE_MODE=gcp` and `GOOGLE_CLOUD_PROJECT` on the job, and give its runtime service account access to the same Firestore database. Create a Cloud Scheduler trigger with cron `30 23 * * *`, timezone `Asia/Kolkata`, and an OAuth-authenticated POST to the job's `:run` endpoint. Grant the scheduler identity permission to invoke that job. When releasing a new image, update both the app and the job. [Schedule Cloud Run Jobs](https://docs.cloud.google.com/run/docs/execute/jobs-on-schedule)

## Hosted hackathon demo

The demo runs in `gemini-hackathon-516509` in Mumbai (`asia-south1`). Cloud Run handles Firebase sign-in, forwards audio to Gemini 3.8 Live, calls the ADK review agent on Agent Runtime, and commits confirmed holdings to Firestore. The Cloud Run service has zero minimum instances and a two-instance limit. [Open FinVoice](https://finvoice-275111934391.asia-south1.run.app)

Sign in with an email/password account created by a project administrator. Account creation is managed through Firebase. The Gemini Enterprise workspace is optional for this Cloud Run deployment. [Manage Firebase users](https://console.firebase.google.com/project/gemini-hackathon-516509/authentication/users)

For the hackathon, choose **Try the demo** on the sign-in page. Each launch starts a fresh two-hour workspace with fictional holdings, trade history, a savings goal, an investor profile, and a target allocation. Reloading the same tab keeps the session. The standard email/password form is available for existing accounts.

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

Run the workspace tests with `.venv/bin/python -m unittest discover -s tests -v`. The tests use FastAPI’s test client and require `httpx`.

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
| `FINVOICE_DEMO_UID` | Dedicated demo account UID. Set it to show the public demo button. |

Deploy the updated bond-review agent before deploying this version to Cloud Run. The agent and API must use the same instrument catalogue. For authenticated cloud testing outside the container, install `requirements-gcp.txt`, set the variables above, and configure Application Default Credentials. Use a secure origin such as localhost or HTTPS for microphone access.

The paper account uses the local simulator in both modes. Broker sandbox connectivity is a separate extension.
