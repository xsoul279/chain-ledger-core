import argparse
import subprocess
from pathlib import Path

import uvicorn

from chainledger.api.dashboard import create_demo_app


def main():
    parser = argparse.ArgumentParser(description="Open the local ChainLedger demo console")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--start-network", action="store_true")
    parser.add_argument("--no-controls", action="store_true")
    args = parser.parse_args()
    project_dir = Path(__file__).resolve().parents[1]
    if args.start_network:
        try:
            subprocess.run(
                ["docker", "compose", "up", "--build", "-d", "--wait"],
                cwd=project_dir,
                check=True,
            )
        except (FileNotFoundError, subprocess.CalledProcessError):
            parser.exit(
                1, "Could not start the network. Check Docker Desktop and port availability.\n"
            )
    print(f"ChainLedger console: http://localhost:{args.port}", flush=True)
    uvicorn.run(
        create_demo_app(project_dir, controls_enabled=not args.no_controls),
        host="127.0.0.1",
        port=args.port,
    )


if __name__ == "__main__":
    main()
