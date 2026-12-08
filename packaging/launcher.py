"""Entry point for the frozen Windows application."""
import sys

from blixo.cli import main

if __name__ == "__main__":
    # double-clicking a .blx file passes its path; open it in the GUI
    if len(sys.argv) == 1 or sys.argv[1].lower().endswith((".blx", ".bwr", ".flx", ".dxf")):
        from blixo.gui.app import run
        sys.exit(run(sys.argv))
    sys.exit(main())
