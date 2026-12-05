"""Constants for SiteScope Connect."""

from datetime import timedelta

DOMAIN = "sitescope_connect"
API_URL = "https://ddqsowtfmelggdslwrzu.supabase.co/functions/v1/ha"
# The public half of SiteScope's signing key (Ed25519, raw 32 bytes, base64). Builds that don't verify are never installed.
PUBLIC_KEY = "lKGB/CTiSRk3U/NcX/o3hPTjLmSTPEx67TMu3vpqpOk="
CHECK_EVERY = timedelta(hours=6)

CONF_INSTALL = "install_id"
CONF_SECRET = "secret"
CONF_INSTALLED = "installed_version"

# where the files go; nothing else under /config is touched
PACKAGE_FILE = "packages/sitescope.yaml"
DOCS_DIR = "sitescope"
