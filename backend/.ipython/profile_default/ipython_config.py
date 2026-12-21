"""IPython profile config: persistent history + navigable ghost suggestions.

Loaded automatically for every IPython start (Django shell uses IPython when
the package is installed — the in60z setup).
"""

c = get_config()  # noqa: F821 (provided by IPython at load time)

# Persistent, navigable ghost autosuggestions (accept with End / →).
try:
    c.TerminalInteractiveShell.autosuggestions_provider = "NavigableAutoSuggestFromHistory"
except Exception:
    pass

# History lives inside this profile dir (history.sqlite), survives container
# recreates via the repo bind mount; gitignored.
c.HistoryAccessor.enabled = True
