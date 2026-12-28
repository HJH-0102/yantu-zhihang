import argparse
import os
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "apps" / "backend"
sys.path.insert(0, str(BACKEND))


def main() -> None:
    parser = argparse.ArgumentParser(description="Initialize deterministic YanTu demo data")
    parser.add_argument("--data-dir", type=Path, default=BACKEND / "data")
    args = parser.parse_args()
    os.environ["YANTU_DATA_DIR"] = str(args.data_dir.resolve())

    from app.db.base import Base
    from app.db.runtime_schema import ensure_runtime_schema
    from app.db.session import SessionLocal, engine
    from app.services.demo import ensure_demo_data

    Base.metadata.create_all(bind=engine)
    ensure_runtime_schema(engine)
    with SessionLocal() as db:
        user = ensure_demo_data(db)
        print(f"Demo data ready for {user.nickname}: {args.data_dir.resolve()}")


if __name__ == "__main__":
    main()
