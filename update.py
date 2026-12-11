import os
import logging
import subprocess
import importlib

logging.basicConfig(
    format="[%(asctime)s] [%(levelname)s] - %(message)s",
    datefmt="%d-%b-%y %H:%M:%S",
    level=logging.INFO,
)
LOGGER = logging.getLogger("ZxUpdate")

try:
    settings = importlib.import_module("config")
except ModuleNotFoundError:
    settings = None

def get_var(key, default=""):
    val = getattr(settings, key, None) if settings else None
    if val is None or val == "":
        val = os.environ.get(key, default)
    return val

# তোমার রিপোর লিংক ডিফল্ট হিসেবে দেওয়া হলো, চাইলে Config Vars থেকে SYNC_REPO_URL দিয়ে বদলাতে পারবে
UPSTREAM_REPO = get_var("SYNC_REPO_URL", "https://github.com")
UPSTREAM_BRANCH = get_var("SYNC_BRANCH", "main")

if UPSTREAM_REPO:
    if os.path.exists(".git"):
        subprocess.run(["rm", "-rf", ".git"], check=False)

    update_cmd = (
        f"git init -q && "
        f"git config user.email 'zxzone@bot.local' && "
        f"git config user.name 'ZxZone' && "
        f"git add . && "
        f"git commit -sm 'local_init' -q && "
        f"git remote add origin {UPSTREAM_REPO} && "
        f"git fetch origin -q && "
        f"git reset --hard origin/{UPSTREAM_BRANCH} -q"
    )
    res = subprocess.run(update_cmd, shell=True)
    if res.returncode == 0:
        LOGGER.info(f"Successfully synced latest code from {UPSTREAM_REPO} [{UPSTREAM_BRANCH}]")
    else:
        LOGGER.error("Failed to sync from upstream repository! Running existing code...")
