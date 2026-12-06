import json
import sys
from pathlib import Path

from sqlalchemy import select

from .database import SessionLocal, init_db
from .models import Policy

DATA = Path(__file__).resolve().parent.parent / "data"


def seed_policies(db=None) -> int:
    own = db is None
    db = db or SessionLocal()
    try:
        existing = set(db.scalars(select(Policy.policy_id)))
        n = 0
        for p in json.loads((DATA / "policies.json").read_text())["policies"]:
            if p["policy_id"] not in existing:
                db.add(Policy(**p)); n += 1
        db.commit()
        return n
    finally:
        if own:
            db.close()


if __name__ == "__main__":
    init_db()
    print(f"seeded {seed_policies()} policies")
