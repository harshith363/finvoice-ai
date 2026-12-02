# FinVoice AI Prototype Brief

## Summary

FinVoice is a voice-first portfolio manager that helps retail investors build, track, review, and act on their own portfolios. When an investor says they bought ₹10,000 worth of bonds, FinVoice identifies the bond, asks for the quantity and purchase date, and clarifies whether ₹10,000 means the purchase cost or face value before previewing and saving the holding after confirmation. Investors can review portfolio performance and compare ways to invest new money based on their goals, time horizon, liquidity needs, and risk tolerance. When the investor chooses an eligible instrument, FinVoice previews the order and submits it to a broker sandbox after a separate confirmation. The five target voice languages are Indian English, Hindi, Tamil, Kannada, and Marathi.

## Core functionalities

1. **Build by voice.** Add or edit stocks, bonds, and mutual funds through follow-up questions and a confirmation screen. Import existing holdings in bulk via CSV.
2. **Track and explain.** Show portfolio value, profit and loss, and asset allocation. Identify the largest contributors to portfolio moves from dated price data and link relevant company disclosures.
3. **Plan and review.** Capture goals, time horizon, liquidity needs, risk tolerance, and target allocation. Flag drift from the investor’s targets.
4. **Compare investments.** Show how available options differ in risk and liquidity and how each would change the existing portfolio.
5. **Confirm and execute.** Preview the instrument, quantity, order type, and estimated cost. Submit the approved sandbox order, show the broker order ID and status, and update holdings when a fill is recorded.

## Proposed stack and data sources

| Layer | Prototype choice |
| --- | --- |
| App | React PWA with Firebase Auth, voice and text input, a holdings view, and confirmation cards |
| Voice and agent | Gemini 3.8 Live for the five target languages, with an ADK agent on Gemini Enterprise Agent Runtime |
| Backend | Python and FastAPI on Cloud Run for deterministic portfolio calculations and server-side confirmation checks. Firestore for holdings, goals, order status, and audit records |
| Data | Synthetic demo holdings, dated price snapshots, and linked company disclosures. NSE end-of-day reports and AMFI NAV downloads are candidate sources for future ingestion |
| Order execution | Upstox sandbox for an eligible test order |

The prototype is positioned as a retail self-service workflow inside a brokerage. For the PS01 demo, show Gemini Enterprise retrieving the investor’s holdings and a sample brokerage portfolio-review policy before proposing an action. The backend binds confirmation to the exact previewed order, prevents duplicate submissions, and records what the investor approved.

## Recommended build roadmap

```mermaid
flowchart TD
    A["1. Portfolio foundation<br/>Holdings ledger, sample prices, P&L and allocation"] --> B["2. Voice entry<br/>Clarify a ₹10,000 bond purchase, preview it, then save"]
    B --> C["3. Portfolio review<br/>Retrieve holdings and brokerage policy through Gemini Enterprise, then compare options"]
    C --> D["4. Sandbox execution<br/>Preview one eligible order, confirm, then show the broker order ID"]
    D --> E["5. Demo testing<br/>Run the workflow in all five languages and record the Kannada demo"]
```

## Hackathon demo

Record one complete journey in Kannada for the 1–2 minute submission video. The investor logs a bond purchase by voice, sees their allocation change, compares options for new money, and approves one sandbox order. End on the saved holding and broker order ID. During rehearsals, test rupee amounts, instrument names, percentages, and spoken corrections in each target language.

## References

- [Build with Gemini hackathon brief](https://hack2skill.com/event/buildwithgemini/)
- [Gemini Live language support](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/live-api/configure-language-voice)
- [NSE end-of-day reports](https://www.nseindia.com/all-reports)
- [AMFI NAV downloads](https://www.amfiindia.com/net-asset-value/nav-download)
- [Upstox sandbox documentation](https://upstox.com/developer/api-documentation/sandbox/)
