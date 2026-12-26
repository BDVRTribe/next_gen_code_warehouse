import os
import json
from datetime import datetime, timezone
from pathlib import Path
from warehouse.logger import log_undo_action, log_event  # Import your logging tools

SNIPPET_DIR = "snippets"

def store_snippet(language, code, description, tags=None, title=None):
    import os, json, uuid
    from datetime import datetime

    if tags is None:
        tags = []

    if title is None:
        title = f"snippet_{uuid.uuid4().hex[:8]}"

    snippet = {
        "title": title,
        "code": code,
        "description": description,
        "tags": tags,
        "created_at": datetime.utcnow().isoformat()
    }

    # Ensure the directory exists
    os.makedirs(f"snippets/{language}", exist_ok=True)

    # Save the file as: snippets/python/title.json
    path = f"snippets/{language}/{title}.json"
    with open(path, "w") as f:
        json.dump(snippet, f, indent=2)

    print(f"💾 Snippet stored at {path}")


def undo_last_action():
    """Reverse the newest logged snippet action. Keep the record if undo fails."""
    logs = list(Path("undo_logs").glob("*.json"))
    if not logs:
        print("No undo logs found.")
        return False

    # The logger prefixes timestamps with the action, e.g. add_2025-06-02T09-45-06.
    last_log = max(logs, key=lambda log: log.stem.rsplit("_", 1)[-1])
    try:
        data = json.loads(last_log.read_text(encoding="utf-8"))
        if isinstance(data, list) and len(data) == 1:
            data = data[0]
            # Older delete records flattened the snippet into a one-item list.
            if (isinstance(data, dict) and "snapshot_before" not in data
                    and ("name" in data or "title" in data)):
                metadata = {"timestamp", "action_type", "filename", "path"}
                data["snapshot_before"] = {
                    key: value for key, value in data.items() if key not in metadata
                }
        if not isinstance(data, dict):
            raise ValueError("Expected a single undo entry.")

        language, filename = data["language"], data["filename"]
        if not all(isinstance(part, str) and part and part not in (".", "..")
                   and Path(part).name == part for part in (language, filename)):
            raise ValueError("Invalid undo target.")
        path = Path(SNIPPET_DIR) / language / filename
        if (Path(SNIPPET_DIR).is_symlink() or path.parent.is_symlink()
                or path.is_symlink() or path.suffix != ".json"):
            raise ValueError("Expected a snippet JSON file.")

        action = data["action_type"].lower()
        if action == "add":
            path.unlink()
        elif action in ("edit", "delete"):
            snapshot = data.get("snapshot_before")
            # Legacy EDIT logs stored the entire snippet file as text.
            if snapshot is None and isinstance(data.get("code"), str):
                snapshot = json.loads(data["code"])
            if not isinstance(snapshot, dict) or "code" not in snapshot:
                raise ValueError("No complete snapshot available to restore.")
            path.parent.mkdir(parents=True, exist_ok=True)
            mode = "x" if action == "delete" else "w"
            with path.open(mode, encoding="utf-8") as file:
                json.dump(snapshot, file, indent=2)
        else:
            raise ValueError("Unknown undo action.")
    except (OSError, KeyError, ValueError, AttributeError) as error:
        print(f"Cannot undo {last_log.name}: {error}")
        return False

    print(f"Reversed {filename} (undo of {action}).")
    try:
        last_log.unlink()
        log_event("undo", path.stem, language, {"action_type": action})
    except OSError as error:
        print(f"Snippet reversed, but could not update the logs: {error}")
        return False
    return True


def restore_snapshot(action):
    """
    Restore a specific snapshot from the undo log entry (used by undo_browser).
    """
    language = action.get("language")
    filename = action.get("filename")
    snapshot = action.get("snapshot_before")

    if not all([language, filename, snapshot]):
        print("❌ Incomplete undo entry. Cannot restore.")
        return

    path = os.path.join(SNIPPET_DIR, language, filename)
    os.makedirs(os.path.dirname(path), exist_ok=True)

    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(snapshot, f, indent=2)
        print(f"✅ Restored '{filename}' in '{language}' from snapshot.")
    except Exception as e:
        print(f"⚠️ Failed to restore file: {e}")


