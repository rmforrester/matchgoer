# Matchgoer product preservation contract

For any task modifying an existing Matchgoer surface:

1. Load [the product capability baseline](docs/MATCHGOER_PRODUCT_CAPABILITY_BASELINE.md) and its [machine-readable records](docs/matchgoer-product-capabilities.json).
2. Identify all capabilities touching that surface, including role and platform differences.
3. State the intended delta before implementation.
4. Preserve every capability not explicitly approved for removal or change.
5. Run applicable preservation tests, including actual navigation entry points where relevant. Automated proof does not replace required physical acceptance.
6. Report any capability loss as **HOLD**.

Absence from a task specification is never permission to remove existing functionality. A regression must never be normalized by changing the baseline. Baseline changes require an explicit founder-approved product decision, or retained evidence of a newly discovered pre-existing capability. Removal authorization defaults to **NO**.

The focused repository contract is `python scripts/test_product_capability_baseline.py`. Also run the existing behavioral tests applicable to the affected surface. Do not broaden testing or redesign unrelated capabilities solely to satisfy documentation.
