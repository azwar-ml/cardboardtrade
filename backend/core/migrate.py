"""All schema migrations in one place. Run with `python -m core.migrate` (from backend/) or at API start-up."""
import sys


def run_migrations():
    from core.db import connection, database_path
    from agents.supplier_discovery.storage import migrate
    from agents.supplier_discovery.onboarding import migrate as migrate_supplier_onboarding
    from agents.supplier_qualification.storage import migrate as migrate_qualification
    from agents.supplier_catalog_intake.storage import migrate as migrate_catalog
    from agents.supplier_stock_monitor.storage import migrate as migrate_stock
    from agents.supplier_stock_monitor.drafts import migrate as migrate_drafts
    from agents.supplier_stock_monitor.email_workspace import migrate as migrate_email_workspace
    from buyer_foundation.storage import migrate as migrate_buyer_foundation
    from agents.buyer_discovery.storage import migrate as migrate_buyer_discovery
    from agents.buyer_rfq.storage import migrate as migrate_buyer_rfq
    from agents.buyer_intent.storage import migrate as migrate_buyer_intent
    from agents.buyer_matching.storage import migrate as migrate_buyer_matching
    from agents.operations.api import migrate as migrate_operations
    # The discovery migration gives a clear error when trade.db is missing, so it goes first.
    # Onboarding needs the file to exist and runs straight after it.
    migrate()
    migrate_supplier_onboarding(database_path())
    migrate_qualification()
    migrate_catalog()
    migrate_stock()
    migrate_drafts()
    migrate_buyer_foundation(connection)
    migrate_buyer_discovery(connection)
    migrate_buyer_rfq(connection)
    migrate_email_workspace()
    migrate_buyer_intent()
    migrate_buyer_matching()
    migrate_operations()


if __name__ == '__main__':
    from pathlib import Path
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[1] / '.env')
    run_migrations()
    print('Migrations finished.')
    sys.exit(0)
