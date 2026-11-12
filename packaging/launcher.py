"""Entry point PyInstaller freezes into Echo-subbed.app."""

import multiprocessing

from echo_subbed.macapp import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
