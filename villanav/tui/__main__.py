# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
import sys

from villanav.tui import run

sys.exit(run(sys.argv[1] if len(sys.argv) > 1 else None))
