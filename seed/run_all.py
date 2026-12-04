# run_all.py  (Yusuf Yigit Yildirim)
# Runs the seed scripts one by one, in foreign-key order.
# Run from the project folder:  python seed/run_all.py
#
# Everyone adds their own seed file to the list below, in the right place.

import os
import subprocess
import sys

SEED_SCRIPTS = [
    "seed_users.py",     # Giray: Role and "User"
    "load_reference_data.py",  # Mehmet Ali: Category, Brand, Season
    "03_colors_occasions.py",  # Hasan: Color and Occasion
    "04_clothing_items.py",    # Hasan: ClothingItem
    "05_outfits.py",     # Yusuf: Outfit and OutfitItem
    # Add the OutfitPlan and WearLog seed here after that module is merged.
]

seed_folder = os.path.dirname(os.path.abspath(__file__))
project_folder = os.path.dirname(seed_folder)

for name in SEED_SCRIPTS:
    path = os.path.join(seed_folder, name)
    if not os.path.exists(path):
        print(f"Skipped {name} (file not found).")
        continue

    print(f"Running {name} ...")
    result = subprocess.run([sys.executable, path], cwd=project_folder)
    if result.returncode != 0:
        print(f"Stopped: {name} failed.")
        sys.exit(1)

print("All seed scripts finished.")
