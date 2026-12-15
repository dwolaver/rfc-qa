"""``python -m rfc_qa.api``: the same as ``rfc-serve``."""

import sys

from rfc_qa.api.command import main

if __name__ == "__main__":
    sys.exit(main())
