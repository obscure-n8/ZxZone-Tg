import os
import subprocess
import sys


def main():
    if os.getenv("DEPLOY_MODE", "vps").lower() == "heroku":
        print("Heroku mode: update.py  (ephemeral filesystem)।")
        sys.exit(0)

    print("git pull করছি...")
    subprocess.run(["git", "pull"], check=True)
    print("requirements is updating...")
    subprocess.run(
        [sys.executable, "-m", "pip", "install", "-r", "requirements.txt"],
        check=True,
    )
    print("update done.Restart (systemd/pm2/docker)।")


if __name__ == "__main__":
    main()
