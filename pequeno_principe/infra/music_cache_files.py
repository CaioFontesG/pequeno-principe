import shutil
from pathlib import Path


class MusicCacheFileSystem:
    def __init__(self, directory: Path):
        self.directory = directory
        directory.mkdir(parents=True, exist_ok=True)

    def safe_name(self, name):
        return bool(name) and Path(name).name == name and name not in {".", ".."}

    def path(self, name):
        if not self.safe_name(name):
            raise ValueError("Nome de arquivo inválido.")
        return self.directory / name

    def list_files(self):
        return [p.name for p in self.directory.iterdir() if p.is_file() or p.is_symlink()]

    def exists(self, name):
        path = self.path(name)
        return path.is_file() and not path.is_symlink()

    def unlink(self, name):
        self.path(name).unlink(missing_ok=True)

    def free_bytes(self):
        return shutil.disk_usage(self.directory).free
