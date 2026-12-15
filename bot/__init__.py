import logging
from logging import FileHandler, StreamHandler, basicConfig, getLogger
from time import time

bot_start_time = time()

basicConfig(
    format="[%(asctime)s] [%(levelname)s] - %(message)s",
    datefmt="%d-%b-%y %H:%M:%S",
    handlers=[FileHandler("zxzone.log"), StreamHandler()],
    level=logging.INFO,
)

getLogger("pyrogram").setLevel(logging.WARNING)
getLogger("wzgram").setLevel(logging.WARNING)
getLogger("urllib3").setLevel(logging.WARNING)

LOGGER = getLogger("ZxZone")
