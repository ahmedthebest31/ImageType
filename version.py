"""The one place the application version is written.

Everything else reads it from here: the window title, the About dialog, the
updater, the Windows file version resource, the installer and the release
workflow. Changing the version means changing this file and the git tag, and
the release workflow refuses to build when the two disagree.
"""

APP_VERSION = "3.0.0"
