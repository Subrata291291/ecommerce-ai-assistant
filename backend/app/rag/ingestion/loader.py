
import json
from pathlib import Path
from typing import Any


POLICY_DATA_PATH = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "policies.json"
)


def load_policies() -> list[dict[str, Any]]:
    if not POLICY_DATA_PATH.exists():
        raise FileNotFoundError(
            f"Policy data file not found: {POLICY_DATA_PATH}"
        )

    with POLICY_DATA_PATH.open("r", encoding="utf-8") as file:
        data = json.load(file)

    if data.get("schema_version") != 1:
        raise ValueError("Unsupported policy schema version.")

    policies = data.get("policies")

    if not isinstance(policies, list) or not policies:
        raise ValueError("No policies found in policy data.")

    policy_ids = set()

    for policy in policies:
        policy_id = policy.get("id")

        if not policy_id:
            raise ValueError("Every policy must have an ID.")

        if policy_id in policy_ids:
            raise ValueError(f"Duplicate policy ID: {policy_id}")

        policy_ids.add(policy_id)

        if not policy.get("title"):
            raise ValueError(f"Policy title missing: {policy_id}")

        if not isinstance(policy.get("sections"), list):
            raise ValueError(
                f"Invalid sections in policy: {policy_id}"
            )

    return policies


def load_policy_by_id(policy_id: str) -> dict[str, Any] | None:
    policies = load_policies()

    for policy in policies:
        if policy["id"] == policy_id:
            return policy

    return None
