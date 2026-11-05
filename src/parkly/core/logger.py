import logging
import sys

logging.basicConfig(
    level=logging.INFO,
    format="[%(levelname)s]    %(asctime)s     %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)

# HTTPX logs the full request URL at INFO, including 2ГИС API keys in query parameters.
logging.getLogger("httpx").setLevel(logging.WARNING)

logger = logging.getLogger("src")
