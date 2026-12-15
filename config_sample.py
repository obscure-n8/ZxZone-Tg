# Remove or comment out the block below after configuring your variables
if True:
    raise SystemExit("Config Error: Please set up 'config.py' properly before starting the bot.")

# Core Credentials
API_ID = 0
API_HASH = ""
BOT_TOKEN = ""
OWNER_ID = 0
MONGO_URI = ""

# Access & Session
SESSION_STRING = ""
CMD_SUFFIX = ""
ALLOWED_GROUPS = ""
ADMIN_USERS = ""

# Storage & Cloud Engine
CLOUD_FOLDER_ID = ""
DIRECT_INDEX_URL = ""
GDRIVE_ID = ""
INDEX_URL = ""
TEAM_DRIVE_MODE = False
PREVENT_DUPLICATES = False
SERVICE_ACCOUNT_MODE = False
RCLONE_DEST = ""
RCLONE_ARGS = ""

# System & Storage Protection
MIN_FREE_DISK_GB = 5 # Pause tasks if free space drops below this (GB)

# Leech & Media Customization
BOT_PM = True
EL_CHANNEL = ""
USER_TRANSMISSION = False
UPLOAD_AS_MEDIA = True
DEFAULT_SPLIT_SIZE = 2097152000 # 2000 MiB safe limit for standard Telegram bots
EQUAL_PARTS = False
ALBUM_MODE = False
FILE_PREFIX = ""
FILE_SUFFIX = ""
CUSTOM_THUMB_GRID = ""

# Task & Queue Control
MAX_CONCURRENT_TASKS = 0
STATUS_PAGE_LIMIT = 4
USER_MAX_TASKS = 0
BOT_TASKS_LIMIT = 0
GLOBAL_QUEUE = 0
DL_QUEUE = 0
UL_QUEUE = 0
TORRENT_DEAD_TIMEOUT = 0

# Transfer Limits (GB)
YTDLP_LIMIT = 0
ARCHIVE_LIMIT = 0
EXTRACT_LIMIT = 0
UPHOSTERS_LIMIT = 0
DIRECT_LIMIT = 0
TORRENT_LIMIT = 0
CLOUD_LIMIT = 0
MEGA_LIMIT = 0
PIXELDRAIN_LIMIT = 0
GOFILE_LIMIT = 0

# Hosting & Streaming APIs
GOFILE_TOKEN = ""
FILELION_API = ""
STREAMWISH_API = ""
PIXELDRAIN_API = ""
BUZZHEAVIER_API = ""
STREAMTAPE_API = ""
DOODSTREAM_API = ""
REAL_DEBRID_API = ""
ALLDEBRID_API = ""
UPTOBOX_TOKEN = ""

# Web Server & Auto-Sync
SERVER_URL = ""
SERVER_PORT = 80
WEB_AUTH_PIN = False
SYNC_REPO_URL = ""
SYNC_BRANCH = "main"

# Access Gate & Monetization
FORCE_SUB_CHANNEL = ""
VERIFY_TOKEN_ENABLED = False
TOKEN_EXPIRY_HOURS = 0 # Time in hours (e.g., 12, 24) | 0 to disable
SHORTENER_DOMAIN = ""
SHORTENER_API_KEY = ""

# Logging & Monitoring
BOT_LOG_CHANNEL = ""
USER_ACTIVITY_LOGS = False
STATUS_REFRESH_SEC = 5
AUTO_CLEAN_MSG_SEC = 0 # Time in seconds (e.g., 60, 120) | 0 to disable

# Automated Feeds & Search
RSS_INTERVAL_SEC = 600
RSS_TARGET_CHAT = ""
TORRENT_SEARCH_API = ""
MAX_SEARCH_RESULTS = 10

# Custom UI & Branding
BOT_HEADER_TEXT = "ZxZone Cloud Engine"
BOT_FOOTER_TEXT = ""
CUSTOM_START_PIC = ""
SUPPORT_GROUP_URL = ""
UPDATES_CHANNEL_URL = ""

# External Engines & Clients
JD_ACCOUNT_EMAIL = ""
JD_ACCOUNT_PASS = ""
MEGA_EMAIL = ""
MEGA_PASSWORD = ""

# Feature Toggles & Restrictions
DISABLE_TORRENTS = False
DISABLE_LEECH = False
DISABLE_MIRROR = False
DISABLE_YTDLP = False
DISABLE_CLONE = False
DISABLE_MULTI_TASKS = False
DISABLE_BULK_TASKS = False
DISABLE_SEEDING = False
DISABLE_DRIVE_LINK = False
DISABLE_INDEX_LINK = False
