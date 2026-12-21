# SPDX-License-Identifier: LGPL-2.1-or-later
"""Regenerate doc/agentic/tools.md with every tool group registered.

FreeCAD runs a file given on its command line as a module named after the
file, once the GUI is initialised, so the GUI tools are registered by then:

    QT_QPA_PLATFORM=offscreen build/relWithDebInfo/bin/FreeCAD tests/agentic/make_tools_reference.py

AGENTIC_TOOLS_MD overrides the output path (CI writes elsewhere and diffs).

The reference lists every tool, so it must not depend on the caller's
environment: with AGENTIC_CAPABILITIES_OFF set, some tools are not registered.
The server reads the variable before this script runs, so the script cannot
drop it; it refuses to write the file instead.
"""

import os
import sys

import Agentic
import tools_reference

status = 1
try:
    if Agentic.config()["capabilitiesOff"]:
        print(
            "make_tools_reference.py: unset AGENTIC_CAPABILITIES_OFF; with capabilities "
            "switched off the reference would leave tools out",
            file=sys.stderr,
        )
    else:
        status = tools_reference.main(os.environ.get("AGENTIC_TOOLS_MD", "doc/agentic/tools.md"))
finally:
    sys.stdout.flush()
    sys.stderr.flush()
    # Leave without the GUI's shutdown, which could stop on a prompt.
    os._exit(status)
