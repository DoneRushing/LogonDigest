"""CLI parsing shared by the offline app and the checkout-only adapter."""

import argparse
from typing import NoReturn


class SafeParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        # argparse can echo unrecognized arguments and invalid values, including retired secrets.
        super().error("Invalid arguments. Use --help. Never put secrets on the command line.")
