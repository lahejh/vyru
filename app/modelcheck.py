"""Before a job: are the ComfyUI nodes and model files it needs actually there?
If not, say so plainly (and later offer an installed alternative or an approved download)."""
from __future__ import annotations

from pathlib import Path

from .clients.comfy import read_workflow


class MissingNodes(RuntimeError):
    def __init__(self, nodes: list[str]):
        super().__init__("ComfyUI is missing these nodes: " + ", ".join(nodes))
        self.nodes = nodes


class MissingModels(FileNotFoundError):
    def __init__(self, files: list[str]):
        super().__init__(2, "missing model files", ", ".join(files))
        self.files = files


class ModelIndex:
    """File names under ComfyUI's models folder, read once and refreshed on demand."""

    def __init__(self, models_dir: str | Path | None):
        self.dir = Path(models_dir) if models_dir else None
        self._names: set[str] | None = None

    def names(self) -> set[str]:
        if self._names is None:
            self._names = set()
            if self.dir and self.dir.is_dir():
                for p in self.dir.rglob("*"):
                    if p.is_file():
                        self._names.add(p.name.lower())
        return self._names

    def refresh(self) -> None:
        self._names = None

    def has(self, filename: str) -> bool:
        return Path(filename.replace("\\", "/")).name.lower() in self.names()


def check_graph(graph: dict, node_types: set[str] | None, index: ModelIndex | None) -> None:
    """Raise MissingNodes or MissingModels with plain names; return quietly if all is there.
    Without a node list or models folder, that part of the check is skipped (not guessed)."""
    if node_types:
        missing = sorted({n["class_type"] for n in graph.values()} - node_types)
        if missing:
            raise MissingNodes(missing)
    if index and index.dir:
        info = read_workflow(graph)
        missing = [m for m in info.models if not index.has(m)]
        if missing:
            raise MissingModels(missing)
