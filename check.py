"""Run the offline suite and read-only checks against this Mac."""
import sys
import subprocess
from pathlib import Path

if __name__ == "__main__":
    subprocess.run([sys.executable, str(Path(__file__).with_name("test_nexus.py"))],check=True)
    if sys.platform == "darwin":
        from agent import process_command
        from ApplicationServices import AXIsProcessTrusted
        print("Accessibility:", "allowed" if AXIsProcessTrusted() else "permission needed")
        for query in ("Check battery", "Check volume"):
            print(query, "→", process_command(query))
    else:
        print("Skipping live Mac checks on this system.")
