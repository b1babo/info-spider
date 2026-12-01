"""入口：全部逻辑在 src/ 里，这里只做分发"""
from src import logging_setup
logging_setup.setup_logging()

from src.cli import main

if __name__ == "__main__":
    main()
