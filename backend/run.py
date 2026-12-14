"""Start the existing backend on the canonical port, independent of shell cwd."""
import os
from pathlib import Path
from dotenv import load_dotenv
import uvicorn

load_dotenv(Path(__file__).with_name('.env'))  # Explicit process variables take precedence.

if __name__ == '__main__':
    from main import app
    uvicorn.run(
        app, host=os.environ.get('HOST', '127.0.0.1'),
        port=int(os.environ.get('PORT', '8000')),
        access_log=os.environ.get('UVICORN_ACCESS_LOG', '1') == '1',
    )
