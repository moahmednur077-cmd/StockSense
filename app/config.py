import os

# Path of the SQLite database file. Override with the STOCKSENSE_DB env var.
DATABASE_PATH = os.environ.get("STOCKSENSE_DB", "stocksense.db")
DATABASE_URL = f"sqlite:///{DATABASE_PATH}"
