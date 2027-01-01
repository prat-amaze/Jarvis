"""Filesystem tools for the act agent: opening and closing applications, and finding files by name."""

import os
import subprocess
from pathlib import Path

from langchain_core.tools import tool
from win32com.client import Dispatch

# Standard user folders only. Not the whole drive: a deliberate privacy and
# performance boundary, not just a default.
SEARCH_ROOTS = [
    Path.home() / "Desktop",
    Path.home() / "Documents",
    Path.home() / "Downloads",
    Path.home() / "Pictures",
    Path.home() / "Videos",
]

MAX_RESULTS = 10


# ---------------------------------------------------------------- leaf: open

@tool
def open_app(name: str) -> str:
    """Opens an app, file, or folder by name or path, via the OS default handler.

    name: an exe name Windows already resolves (e.g. "chrome.exe", "notepad.exe")
    or a full path. Returns a confirmation, or the error if nothing opened.
    """
    try:
        os.startfile(name)
    except OSError as e:
        return f"Could not open {name}: {e}"
    return f"Opened {name}."


# ---------------------------------------------------------------- leaf: search

def _scope_clause() -> str:
    """The SQL SCOPE clause restricting a search to the roots that exist, or "" if none do."""
    roots = [root for root in SEARCH_ROOTS if root.exists()]
    return " OR ".join(f"SCOPE='file:{root}'" for root in roots)


def _build_query_sql(query: str, scope: str) -> str:
    """The Windows Search SQL for files whose name contains query, newest first."""
    safe_query = query.replace("'", "''")
    return (
        f"SELECT TOP {MAX_RESULTS} System.ItemPathDisplay, System.DateModified "
        f"FROM SystemIndex "
        f"WHERE ({scope}) "
        f"AND System.FileName LIKE '%{safe_query}%' "
        f"AND System.ItemType <> 'Directory' "
        f"ORDER BY System.DateModified DESC"
    )


@tool
def find_files(query: str) -> list[Path]:
    """Files under the standard user folders whose name contains query, newest first.

    Queries the Windows Search index (the same one Explorer and Start menu
    search use) instead of walking the disk, so this returns instantly
    regardless of folder size, slow cloud-synced folders, or junctions.

    query: matched case-insensitively against the filename only, not the full path.
    Capped to MAX_RESULTS.
    """
    scope = _scope_clause()
    if not scope:
        return []

    connection = Dispatch("ADODB.Connection")
    connection.Open("Provider=Search.CollatorDSO;Extended Properties='Application=Windows';")
    try:
        recordset = connection.Execute(_build_query_sql(query, scope))[0]
        matches = []
        while not recordset.EOF:
            matches.append(Path(recordset.Fields.Item("System.ItemPathDisplay").Value))
            recordset.MoveNext()
        return matches
    finally:
        connection.Close()


# ---------------------------------------------------------------- leaf: read

@tool
def read_file(path: str) -> str:
    """The text content of a file, given its path.

    Refuses .env files outright. Returns an error string instead of the
    content if the path doesn't exist or isn't a text file.
    """
    file_path = Path(path)
    if file_path.name.lower().startswith(".env"):
        return "Refusing to read .env files."
    try:
        return file_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return f"No such file: {path}"
    except UnicodeDecodeError:
        return f"{path} isn't a text file."


# ---------------------------------------------------------------- leaf: close

@tool
def close_app(name: str) -> str:
    """Closes a running app by its process name (e.g. "notepad.exe").

    Asks the process to close gracefully; does not force-kill it.
    """
    result = subprocess.run(
        ["taskkill", "/IM", name],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        error = result.stderr.strip() or result.stdout.strip()
        return f"Could not close {name}: {error}"
    return f"Closed {name}."


# ---------------------------------------------------------------- leaf: edit

@tool
def edit_file(path: str, old_text: str, new_text: str) -> str:
    """Replaces old_text with new_text everywhere it appears in a text file.

    Refuses .env files. Returns an error string if the path doesn't exist,
    isn't a text file, or old_text isn't found in it.
    """
    file_path = Path(path)
    if file_path.name.lower().startswith(".env"):
        return "Refusing to edit .env files."
    try:
        content = file_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return f"No such file: {path}"
    except UnicodeDecodeError:
        return f"{path} isn't a text file."

    if old_text not in content:
        return f"Could not find the text to replace in {path}."

    file_path.write_text(content.replace(old_text, new_text), encoding="utf-8")
    return f"Updated {path}."


# ---------------------------------------------------------------- leaf: create

@tool
def create_file(path: str, content: str) -> str:
    """Creates a new text file with the given content. Never overwrites an existing one.

    Creates any missing parent folders. Returns an error string if a file
    already exists at path; use edit_file to change it instead.
    """
    file_path = Path(path)
    if file_path.exists():
        return f"{path} already exists. Use edit_file to change it."
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text(content, encoding="utf-8")
    return f"Created {path}."


# ---------------------------------------------------------------- leaf: overwrite

@tool
def write_file(path: str, content: str) -> str:
    """Overwrites a file with the given content, replacing whatever was there.

    Creates the file, and any missing parent folders, if it doesn't exist yet.
    """
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text(content, encoding="utf-8")
    return f"Wrote {path}."
