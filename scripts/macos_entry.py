"""Finder launch and child conversion entry points for the frozen app."""

import sys

if __name__ == "__main__":
    # The PyInstaller executable is the app itself, not a general Python interpreter.
    if sys.argv[1:3] == ["--worker", "convert"]:
        from band2score.cli import main

        sys.exit(main(sys.argv[2:]))

    from band2score.gui import main

    main()
