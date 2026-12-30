"""Compatibility entry point for previously installed DSH clients."""
import argparse
from pathlib import Path
import hub

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--key",type=Path,required=True)
    args=p.parse_args()
    hub.mcp(args.key.read_text().strip())
