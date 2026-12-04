import os

from .bonds import BondPurchase, validate_purchase
from .policy import demo_policy_review, policy_rule


def review_demo_portfolio() -> dict:
    """Get the seeded demo portfolio, its deterministic findings and applied policy sources."""
    return demo_policy_review()


def lookup_portfolio_rule(rule_id: str) -> dict:
    """Look up one approved FinVoice investment policy rule by its ID."""
    return policy_rule(rule_id) or {"error": "No approved rule with that ID."}


def review_bond_purchase(instrument: str, units: int, purchase_date: str, total_cost: str) -> dict:
    """Check a past purchase against the FinVoice demo holding-record policy."""
    try:
        purchase = BondPurchase(instrument=instrument, units=units, purchase_date=purchase_date,
                                total_cost=total_cost)
        return {"holding": validate_purchase(purchase), "policy": "bond-entry-v1"}
    except ValueError as error:
        return {"error": str(error)}


def make_agent():
    from google.adk.agents import Agent
    from vertexai.agent_engines import AdkApp

    agent = Agent(
        name="finvoice_bond_review",
        model=os.getenv("FINVOICE_REVIEW_MODEL", "gemini-3.5-flash"),
        instruction=("Review a proposed past bond purchase using review_bond_purchase with the exact "
                     "supplied fields. Ask for missing purchase fields. For a portfolio review, call "
                     "review_demo_portfolio and label the results as synthetic. Use lookup_portfolio_rule "
                     "for follow-up questions about a rule. Cite only returned sources and use only "
                     "the tool's figures. Explain missing data and avoid suitability or trading conclusions."),
        tools=[review_bond_purchase, review_demo_portfolio, lookup_portfolio_rule],
    )
    return AdkApp(agent=agent)
