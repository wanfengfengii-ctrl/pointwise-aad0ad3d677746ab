from argparse import ArgumentParser
import json
from pathlib import Path

from desks.bootstrap import initialize_venue


def main():
    parser = ArgumentParser(description="Serve the sample guide desk on loopback.")
    parser.add_argument("--host", choices=["127.0.0.1"], default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--state", type=Path, default=Path(".pointwise-venue"))
    args = parser.parse_args()
    samples = Path(__file__).resolve().parent / "samples"
    config = json.loads((samples / "venue.json").read_text(encoding="utf-8"))
    definition = json.loads((samples / "morning.json").read_text(encoding="utf-8"))
    runtime = initialize_venue(args.state, config)
    try:
        runtime.reception.publish_revision(definition.pop("revision"), definition)
        with runtime.http_server((args.host, args.port)) as server:
            print(f"Guide desk listening on {args.host}:{server.server_port}", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
    finally:
        runtime.close()


if __name__ == "__main__":
    main()
