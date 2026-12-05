# Database and first-run setup

`db.ts` opens the shared SQLite database and initializes the application tables. At the first console sign-in, `ensureConsoleAdmin` provisions one Super Admin if the users table is empty and `CONSOLE_ADMIN_PASSWORD` is configured. Set `CONSOLE_ADMIN_EMAIL` to choose the initial identity. Subsequent accounts are created by a Super Admin in Users & Roles.

Normal startup leaves business tables empty. Supplier, buyer, inventory, freight and pricing records are entered through their operating workflows. Synthetic data can be loaded by explicit test fixtures in disposable staging databases. Earlier rows labeled as modeled inventory, demo buyers or generated supplier lists are excluded from the normal listings.

To test an upgrade, use a separate disposable `TRADE_DATA_DIR`. See [shared database ownership](../../../../docs/architecture/shared-db.md) and the [role decision](../../../../docs/DECISIONS.md#d-017--console-role-and-cost-permissions).
