#!/usr/bin/env python3
"""
Parse top output log and generate LIST_OF_BASE_PROCESSES.md
Classifies processes as Stock Arch or Azzio Addition.
"""

import re
from pathlib import Path

def extract_processes(log_path: Path) -> list[str]:
    processes = set()
    with log_path.open() as f:
        for line in f:
            if re.match(r'^\s*\d+\s+', line):
                parts = line.split()
                if len(parts) >= 12:
                    cmd = parts[-1]
                    processes.add(cmd)
    return sorted(processes)

def classify(process: str) -> str:
    if process.startswith("azzio"):
        return "Azzio Addition"
    return "Stock Arch"

def main():
    log_file = Path("cpu_procs.log")
    output_file = Path("LIST_OF_BASE_PROCESSES.md")

    if not log_file.exists():
        print(f"Error: {log_file} not found in working directory")
        return

    processes = extract_processes(log_file)

    with output_file.open("w") as f:
        f.write("# Base Processes\n\n")
        f.write("## Stock Arch Processes\n\n")
        stock = [p for p in processes if classify(p) == "Stock Arch"]
        for p in stock:
            f.write(f"{p} - Stock Arch\n")

        f.write("\n## Azzio Addition Processes\n\n")
        azzio = [p for p in processes if classify(p) == "Azzio Addition"]
        for p in azzio:
            f.write(f"{p} - Azzio Addition\n")

    print(f"Wrote {len(processes)} unique processes to {output_file}")
    print(f"  Stock Arch: {len(stock)}")
    print(f"  Azzio Addition: {len(azzio)}")

if __name__ == "__main__":
    main()
