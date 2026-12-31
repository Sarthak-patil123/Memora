import os
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID

from app.connectors.simulated import Invalid


class Artifacts:
    def __init__(self, root: Path, source: UUID):
        self.folder = root / str(source)

    def get(self, digest: str) -> bytes:
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise Invalid
        with (self.folder / digest).open("rb") as f:
            data = f.read(1048577)
        if len(data) > 1048576 or sha256(data).hexdigest() != digest:
            raise Invalid
        return data

    def verify(self, digest: str) -> bool:
        try:
            self.get(digest)
            return True
        except (OSError, Invalid):
            return False

    def put(self, data: bytes) -> str:
        if not 0 < len(data) <= 1048576:
            raise Invalid
        digest = sha256(data).hexdigest()
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        target = self.folder / digest
        if not target.exists():
            with NamedTemporaryFile(dir=self.folder, delete=False) as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            # Publish without replacing a file another worker has opened for verification.
            try:
                if os.name == "nt":
                    os.rename(f.name, target)
                else:
                    os.link(f.name, target)
            except FileExistsError:
                pass
            finally:
                Path(f.name).unlink(missing_ok=True)
        self.get(digest)
        return digest
