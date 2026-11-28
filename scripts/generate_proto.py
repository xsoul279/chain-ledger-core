import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    output = ROOT / "src" / "chainledger" / "network" / "generated"
    output.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "grpc_tools.protoc",
            f"-I{ROOT / 'proto'}",
            f"--python_out={output}",
            f"--grpc_python_out={output}",
            str(ROOT / "proto" / "peer.proto"),
        ],
        check=True,
    )
    grpc_file = output / "peer_pb2_grpc.py"
    grpc_file.write_text(
        grpc_file.read_text().replace(
            "import peer_pb2 as peer__pb2", "from . import peer_pb2 as peer__pb2"
        )
    )
    print("Generated protobuf and gRPC modules.")


if __name__ == "__main__":
    main()
