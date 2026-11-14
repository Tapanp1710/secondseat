"""WovenWhale (Simulated) — synthetic business environment for SecondSeat.

A FICTIONAL handwoven-menswear direct-to-consumer brand. Every record produced by this
package (people, customers, suppliers, products, orders, messages) is invented; only
generic business-domain concepts (handloom shirts and kurtas, Indian D2C operations)
inform the simulation. No real company data, code or credentials are used.

    python -m database.seed.wovenwhale --database-url URL [--reset] [--seed N] [--scale F]
        [--start 2026-05-13] [--as-of 2026-11-10] [--dry-run] [--out-dir DIR]

Deterministic: all randomness comes from numpy Generators derived from --seed.
"""
from .config import GENERATOR_VERSION, ORG_NAME  # noqa: F401
