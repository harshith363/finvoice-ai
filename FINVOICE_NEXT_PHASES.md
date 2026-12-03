# FinVoice next implementation phases

Planning baseline · 3 December 2026

## Current app and delivery order

Overview places the portfolio summary beside FinVoice chat, with compact holdings and demo market data below. Its allocation donut uses recorded purchase cost and its estimated valuations are separate. Holdings lists recorded purchase lots. Market analysis exposes catalogue instruments and a **Record purchase** action for past purchases. The local run confirmed the Overview and manual purchase dialog placements. The voice plan builds on the existing Gemini Live session, transcript, waveform toolbar, purchase sheet and analysis result sheet.

| Phase | User outcome | Exit gate |
| --- | --- | --- |
| 1. Policy-grounded review | Understand a finding and inspect its supporting policy and data | The FinVoice and Gemini Enterprise demos cite the same approved policy version |
| 2. Investor guidance and goals | Save goals and compare ways to fund them | Confirmed inputs survive reload and produce reproducible scenarios |
| 3. Target allocation and drift | Set an allocation and see meaningful deviations | Alerts match dated valuations, thresholds and coverage |
| 4. Mock buying and selling | Preview and simulate trades | Cash, lots and fills reconcile after retries and reloads |

## Shared interface and audio behavior

- Keep Overview focused on portfolio status and next actions. Add **Plan** beside Holdings in phase 2 and **Mock orders** in phase 4. Preserve one voice session across navigation and use the active app language for spoken responses and cards.
- Reuse the existing result sheet for read-only answers. For edits, show one active sheet beside the transcript on wide screens and below it on narrow screens. Keep minimize, restore and mic controls reachable. Restore keyboard focus on dismissal, announce statuses once and include text labels for chart values.
- Provide a manual entry point for every workflow. Let speech retrieve results and populate editable drafts. Use a button to explicitly confirm profile, goal, target and mock order writes after a visible preview. A pause, generic acknowledgement or spoken correction cannot confirm a write.
- Use the same server-generated amounts, quantities, dates and status for the interface and audio. Store money in integer paise and allocation in basis points. Keep instrument symbols and ISINs intact in all five languages. Read back amounts, percentages, dates, quantity units and buy/sell direction in the selected locale.
- Associate responses with a turn and draft revision. Discard late results that would overwrite a newer correction. Minimize a draft during an intent switch and allow the user to resume or discard it. On disconnect, preserve pending edits where possible and fetch the server’s recorded result before retrying a confirmed request. Keep raw audio and transcripts out of operational logs.

## Phase 1 · Policy-grounded portfolio review

### Policy and implementation

- Author a versioned **FinVoice demo investment policy** using CFA Institute’s investment policy statement framework. Cover investment objectives, time horizon, liquidity, willingness and capacity to take risk, diversification and rebalancing. Add prototype rules for valuation coverage and incomplete inputs. Give each rule a stable ID, effective date, applicability conditions, source section and link. Use original policy wording and label thresholds as demo or investor-defined settings. [CFA Institute portfolio planning and construction](https://www.cfainstitute.org/insights/professional-learning/refresher-readings/2026/basics-of-portfolio-planning-and-construction) · [CFA Institute Standard III(C) Suitability](https://www.cfainstitute.org/standards/professionals/code-ethics-standards/standards-of-practice-iii-c)
- Use an approved policy version as the ADK agent’s reference. Start with lookup by rule ID or topic. Give the agent read-only tools for the authenticated portfolio snapshot, policy and deterministic portfolio checks. Keep the existing bond-entry review in service. For the Gemini Enterprise demo use seeded synthetic holdings. Bind app requests to the current account and enforce agent access with a scoped, expiring request at the FastAPI boundary.
- Return a dated report with valuation basis, holdings priced and total, policy version and a list of findings. Each finding includes the rule ID, observation, supporting figures, limitations and source link. Reject unknown rule references. Keep news citations separate from policy citations. If policy retrieval fails or inputs are missing, show the available facts and state which conclusions are pending.

### UI and audio

- Add **Review portfolio** at the bottom of the Overview summary and above the full Holdings table. Show the same report card in the manual flow and the voice result sheet. Lead with the key finding and coverage. Add an expandable **Policy sources** section with the applied rule and link. An empty portfolio offers **Record a purchase**.
- “Review my portfolio” reads the main finding, date and any material data gap. “Why was this flagged?” opens the relevant evidence and speaks the triggering value. “What do you need from me?” names the missing inputs and opens the relevant form when available.

**Acceptance.** Exercise empty, fully priced and partially priced portfolios, unavailable policy, stale data, unsupported citations and cross-account reads. Verify that spoken values match the card and that both the app and Gemini Enterprise retrieve the same policy version.

## Phase 2 · Investor guidance, profile and goals

### Data and implementation

- Start with one investor profile and multiple goals. Capture goal name, target amount and date, current earmarked amount, contribution amount and cadence, and priority. Capture liquidity needs, horizon, investing experience, willingness to accept losses and financial capacity to absorb them. Keep unknown answers unset and record the last review date. Show conflicting responses for clarification.
- Version profiles and goals per account in SQLite and Firestore. Treat goal progress as funds the user has earmarked. If balance linking is added later, prevent double counting. Use expected revisions for edits and recalculate comparisons when inputs change.
- Show educational options using a zero-growth baseline, needed contribution per period and alternatives for the contribution or deadline. Explain liquidity and risk trade-offs with synthetic scenarios and visible assumptions. Personalized security recommendations would require a separate India-specific compliance review before release. [SEBI investor guidance on investment advisers](https://investor.sebi.gov.in/investment_advisor.html) · [CFA Institute Standard III(C) Suitability](https://www.cfainstitute.org/standards/professionals/code-ethics-standards/standards-of-practice-iii-c)

### UI and audio

- Put **Goals** first on Plan, with progress as both a bar and amounts, followed by **Investor profile** and its edit action. Each goal offers **Compare options** with the horizon, periodic contribution, projected gap and assumptions. Overview offers **Set a goal** or **View plan**.
- “I need ₹5 lakh in three years for a car” opens a goal draft and asks one question at a time. “Make it four years” updates the current draft and refreshes the preview. Read back the target amount and date before save. “What if I put aside ₹10,000 monthly?” shows the comparison and speaks the estimated gap or surplus without saving a change.

**Acceptance.** Create, correct, save and reload a goal using both manual controls and voice. Check date and currency interpretation, contribution cadence, edge dates, zero-growth arithmetic, optional answers, conflicting responses, stale edits and comparisons without a profile.

## Phase 3 · Target allocation and drift alerts

### Valuation and alerts

- Store one active target mix per portfolio with revision history. Share bucket identifiers across the editor, valuation and policy. Use government bonds, corporate bonds, equity, commodities and mutual funds. Add mock cash as an explicit scope option in phase 4. Validate that the total is exactly 10,000 basis points and preview the target, band, portfolio scope and effective date before saving.
- Use market values from a single dated snapshot. Calculate signed drift as actual weight minus target weight. Example: 56% actual and 50% target produces +6 percentage points and breaches a 5-point band. Use an editable 5-point demo default and trigger at or above the chosen band. Keep the Overview donut labelled as purchase-cost allocation. [CFA Institute portfolio planning and construction](https://www.cfainstitute.org/insights/professional-learning/refresher-readings/2026/basics-of-portfolio-planning-and-construction) · [Vanguard investor guidance on rebalancing](https://investor.vanguard.com/investor-resources-education/portfolio-management/rebalancing-your-portfolio)
- Show the known-value subset and unpriced positions when coverage is incomplete. Suppress portfolio-wide breach alerts for incomplete, stale or zero-value snapshots. Define freshness against the demo calendar and show the replay date.
- Recompute after target saves, confirmed holding changes and eligible valuation changes. Start with in-app alerts. Keep one active breach per portfolio, target version and bucket. Update it on refresh, clear it on a valid in-band snapshot, and create a new breach if it recurs. Acknowledgement marks the active alert read. Offer contribution scenarios to show how new money could narrow a gap.

### UI and audio

- Place **Target allocation** beneath Goals in Plan. Use aligned actual and target bars with text values, drift and coverage. Display the unallocated percentage while editing. Show the top active breach or a valuation limitation on Overview, with a link to the affected row. Include the date, threshold and acknowledgement control in the alert.
- “Am I off target?” gives the largest breach or the coverage limitation. “Set equity to 50%” starts or revises a draft and asks how to distribute the remainder. “Why did I get this alert?” opens the relevant row and reads the actual weight, target and threshold. Speak alerts in response to a request.

**Acceptance.** Verify equality at the threshold, over- and underweight signs, rounding, exact totals, duplicate suppression, breach recovery, stale targets and missing marks. Check that the cost and market-value screens identify their respective denominators.

## Phase 4 · Mock buying and selling

### Simulator and ledger

- Start with a paper account funded by explicit synthetic cash and market orders for a small set of liquid demo equities. Use a server-controlled replay mark from the dated historical dataset. Document the simulated fee rule, quote expiry and fill timing. Keep mock lots and cash separate from the recorded purchase ledger. Offer an explicit scope selector for displaying simulated allocation impact.
- Bind confirmation to the account, side, instrument, quantity, order type, quote mark, fees, expiry and draft revision. Price or quantity changes require a fresh preview. Recheck eligibility, cash and available shares server-side in the same transaction that applies the fill. Use stable order and fill IDs so repeat confirmation returns the original result.
- Support submitted, filled and rejected states. Add cancellation if a pending interval is introduced. Start with whole-order fills at the approved demo mark. Save order, fill, cash delta and lot changes atomically. On sells, consume FIFO lots, apply deterministic paise rounding, and record fees, proceeds and realized simulated P&L. Concurrent orders must respect share and cash availability.
- Keep limit orders, partial fills and broker connectivity for later extensions. Label the release **Simulation** on every order surface.

### UI and audio

- Add **Mock orders** with cash, positions, orders and fill details. Add **Mock buy** beside instrument actions in Market analysis and **Mock sell** beside eligible mock positions. The ticket shows direction, quantity, shares or cash available, demo mark and date, estimated total and fees. After confirmation show the mock order ID, fill, status and new balance or quantity.
- “Mock buy five shares of Reliance” opens a populated ticket. “Sell two from my mock position” asks which instrument if ambiguous. Clarify phrases that could refer to a past purchase or simulated order. Confirm the ticker and exchange when names are similar. Read back side, quantity, estimate and simulation status before confirmation. Speak the persisted result after the button is pressed. “Cancel” discards an unsubmitted draft or opens cancellation controls for an eligible pending order.

**Acceptance.** Mock buy, sell part of a position, sell the remainder and reload to verify FIFO cost basis, cash and realized P&L. Test unsupported assets, insufficient funds and units, stale quotes, concurrent sells, duplicate confirms and reconnect after a success. Check manual purchase records remain isolated from mock transactions.

## Integration and release gates

- Deliver the phases in order. Phase 1 works before a profile exists. Phase 2 adds investor context to the review. Phase 3 consumes approved targets and dated valuations. Phase 4 uses the same allocation logic for the selected mock portfolio scope.
- Exercise manual and voice entry points locally and in cloud mode with synthetic data. Check narrow and wide layouts, focus, empty and error states, direct navigation, microphone denial, disconnects, reload and account isolation.
- Verify Indian English, Hindi, Tamil, Kannada and Marathi. Include code-switching, lakh and crore amounts, decimal quantities, percentage-point values, near-matching symbols and mid-sentence corrections. Check the readback against the submitted preview and stored values.
- Rehearse a Kannada demo with the recorded purchase, sourced review, time-bound goal, contribution comparison, drift alert, mock buy and mock sell. Seed dates and holdings so the results can be reproduced.
