# run_all.py  (Yusuf Yigit Yildirim)
# Runs every seed script in number order: 01_..., 02_..., 03_... and so on.
# Run from the project folder:  python seed/run_all.py

import glob
import os
import subprocess
import sys

seed_folder = os.path.dirname(os.path.abspath(__file__))
project_folder = os.path.dirname(seed_folder)

scripts = sorted(glob.glob(os.path.join(seed_folder, "[0-9][0-9]_*.py")))

for script in scripts:
    print(f"Running {os.path.basename(script)} ...")
    result = subprocess.run([sys.executable, script], cwd=project_folder)
    if result.returncode != 0:
        print(f"Stopped: {os.path.basename(script)} failed.")
        sys.exit(1)

print("All seed scripts finished.")
