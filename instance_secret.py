"""Load a stable Flask session secret without requiring a local setup step."""
import os
import secrets
import tempfile
from pathlib import Path


def load_instance_secret(instance_path):
    path = Path(instance_path) / ".session-key"
    if not path.exists():
        with tempfile.NamedTemporaryFile(mode="w", encoding="ascii", dir=path.parent, delete=False) as handle:
            handle.write(secrets.token_hex(32))
            temporary = Path(handle.name)
        try:
            if os.name == "nt":
                temporary.rename(path)
            else:
                os.link(temporary, path)
        except FileExistsError:
            pass
        finally:
            temporary.unlink(missing_ok=True)
    return path.read_text(encoding="ascii").strip()
