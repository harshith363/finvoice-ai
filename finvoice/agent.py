import os

from .bonds import BondPurchase, validate_purchase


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
        instruction=("You review proposed entries for past bond purchases. Always call "
                     "review_bond_purchase with the exact supplied fields when all are present. "
                     "Ask for missing details. Explain the result and policy in plain language. "
                     "This check does not save holdings or place orders."),
        tools=[review_bond_purchase],
    )
    return AdkApp(agent=agent)
