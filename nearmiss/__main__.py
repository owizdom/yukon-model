"""`python -m nearmiss <command>`."""

import sys

from nearmiss.cli import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
