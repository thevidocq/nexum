"""Run the simulator: python -m simulator (listens on 0.0.0.0:8090)."""

import logging
import os

import uvicorn

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    uvicorn.run("simulator.app:app", host="0.0.0.0",  # noqa: S104 - container port, internal network only
                port=int(os.environ.get("NEXUM_SIMULATOR_PORT", "8090")),
                access_log=False, log_level="warning")
