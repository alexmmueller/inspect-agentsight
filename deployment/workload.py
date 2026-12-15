"""Fixed harmless public workload. No credentials, network or configurable shell."""
from pathlib import Path
import subprocess
import sys
import time


def perform_demo(directory):
    subprocess.run([sys.executable, '-c',
                    "from pathlib import Path; import sys; "
                    "Path(sys.argv[1]).write_text('public demo\\\\n')",
                    str(Path(directory) / 'agentsight-public-demo.txt')], check=True)


if __name__ == '__main__':
    while not Path('/tmp/go').exists():
        time.sleep(.1)
    perform_demo('/tmp')
    while True:
        time.sleep(1)
