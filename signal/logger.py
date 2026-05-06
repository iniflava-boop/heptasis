"""
utils/logger.py
Centralized logging dengan loguru — auto-rotate, colored output
"""

import sys
from loguru import logger
from config.settings import settings

# Hapus handler default
logger.remove()

# Console output (berwarna)
logger.add(
    sys.stdout,
    level=settings.log_level,
    format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan> - <level>{message}</level>",
    colorize=True,
)

# File output — auto rotate 10MB, simpan 7 hari
logger.add(
    "logs/agent_{time:YYYY-MM-DD}.log",
    level="DEBUG",
    rotation="10 MB",
    retention="7 days",
    compression="zip",
    format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name} - {message}",
    encoding="utf-8",
)

log = logger
