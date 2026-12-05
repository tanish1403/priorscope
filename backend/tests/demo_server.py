"""Runs the real app against a FAKE internet (fake model + fake paper sources) for UI tests and demos.
Usage: python -m tests.demo_server PORT DATA_DIR      (run from the backend/ folder)"""
import sys

import uvicorn

from priorscope.api.app import create_app
from priorscope.config import Settings

from tests.fakes import Net

if __name__ == "__main__":
    port, data = int(sys.argv[1]), sys.argv[2]
    from priorscope.sources import base
    base.limiter_for = lambda name, interval: base.RateLimiter(0)
    app = create_app(Settings(data_dir=data, secret_key="demo-secret"), transport=Net().transport())
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
