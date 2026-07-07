"""
Centralized logging configuration for Junto.
Sets up rotating file and console logging with a consistent format.
Designed to be called once at application startup to guard against double initialization.
"""

import logging
import logging.handlers
import sys
from pathlib import Path

_initialized = False
_scraper_logger = None


def get_scraper_logger():
    """
    Returns a dedicated logger for scraping operations that writes to logs/scraping.log.
    Separate from the main junto.log to facilitate scraping-specific troubleshooting.
    """
    global _scraper_logger
    
    if _scraper_logger is not None:
        return _scraper_logger
    
    # Create logs directory if it doesn't exist
    log_path = Path("logs")
    log_path.mkdir(exist_ok=True, parents=True)
    
    # Define format: timestamp | level | message
    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    
    # Create dedicated scraper logger
    _scraper_logger = logging.getLogger("scraper")
    _scraper_logger.setLevel(logging.DEBUG)
    _scraper_logger.propagate = False  # Don't propagate to root logger
    
    # Remove any existing handlers
    _scraper_logger.handlers.clear()
    
    # File handler with rotation (size-based) for scraping.log
    log_file = log_path / "scraping.log"
    file_handler = logging.handlers.RotatingFileHandler(
        filename=str(log_file),
        maxBytes=10_485_760,  # 10 MB
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(formatter)
    _scraper_logger.addHandler(file_handler)
    
    return _scraper_logger


def initialize_logging(
    level: int = logging.INFO,
    log_dir: str = "logs",
    max_bytes: int = 10_485_760,  # 10 MB
    backup_count: int = 3,
) -> None:
    """
    Initialize centralized logging with file rotation and console output.
    
    Args:
        level: Logging level (default: logging.INFO)
        log_dir: Directory for log files (default: "logs")
        max_bytes: Max size per log file before rotation (default: 10 MB)
        backup_count: Number of historical log files to keep (default: 3)
    
    This function is idempotent: calling it multiple times has no effect after
    the first call, preventing logging duplication.
    """
    global _initialized
    
    if _initialized:
        return
    
    _initialized = True
    
    # Create logs directory if it doesn't exist
    log_path = Path(log_dir)
    log_path.mkdir(exist_ok=True, parents=True)
    
    # Define format: timestamp | level | logger name | message
    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)-20s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    
    # Configure root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(level)
    
    # Remove any existing handlers to prevent duplicates
    root_logger.handlers.clear()
    
    # File handler with rotation (size-based)
    log_file = log_path / "junto.log"
    file_handler = logging.handlers.RotatingFileHandler(
        filename=str(log_file),
        maxBytes=max_bytes,
        backupCount=backup_count,
        encoding="utf-8",
    )
    file_handler.setLevel(level)
    file_handler.setFormatter(formatter)
    root_logger.addHandler(file_handler)
    
    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(level)
    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)
    
    # Log initialization message
    logger = logging.getLogger(__name__)
    logger.info("Logging initialized (level=%s, log_dir=%s)", logging.getLevelName(level), log_dir)
