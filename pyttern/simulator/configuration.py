"""Environment and variable binding representation for Pyttern."""

from __future__ import annotations

from collections.abc import ItemsView, Iterator, KeysView, Mapping, ValuesView
from dataclasses import dataclass
from typing import Any, NamedTuple

from loguru import logger

from ..treesitter.tree_arena import NodeId, TreeArena

_PRIVATE_TOKEN = object()


class Configuration(NamedTuple):
    """Simulation state tuple capturing PDA state, TreeArena node index, stack, environment, and history."""

    state: int
    node_id: NodeId
    stack: str
    environment: Environment
    history: list[Any]

    @property
    def parse_tree(self) -> NodeId:
        return self.node_id

    @property
    def action(self) -> str:
        return self.stack

    @property
    def node(self) -> NodeId:
        return self.node_id


@dataclass(frozen=True)
class Environment:
    """Immutable mapping of wildcard variable names to bound `NodeId` indices (or None)."""

    mapping: dict[str, Any]
    _cached_hash: int | None = None

    def __init__(self, mapping: Mapping[str, Any] | None = None, *, _secret: object = None) -> None:
        if _secret is not _PRIVATE_TOKEN:
            raise RuntimeError(
                "Environment constructor is private. Use Environment.empty() or merge()."
            )
        object.__setattr__(self, "mapping", dict(mapping) if mapping is not None else {})
        object.__setattr__(self, "_cached_hash", None)

    @classmethod
    def _create(cls, mapping: Mapping[str, Any]) -> Environment:
        return cls(mapping, _secret=_PRIVATE_TOKEN)

    @classmethod
    def empty(cls) -> Environment:
        return cls._create({})

    @classmethod
    def from_dict(cls, mapping: Mapping[str, Any] | Environment | None = None) -> Environment:
        if mapping is None:
            return cls.empty()
        if isinstance(mapping, Environment):
            return mapping
        return cls._create(dict(mapping))

    def merge(
        self,
        other: Environment | Mapping[str, Any],
        tree: TreeArena | None = None,
    ) -> Environment | None:
        """Merge this environment with another, checking for conflicting bindings."""
        if not self.mapping:
            return other if isinstance(other, Environment) else Environment.from_dict(other)
        if not isinstance(other, Environment):
            other = Environment.from_dict(other)
        if not other.mapping:
            return self

        for key, val in self.mapping.items():
            if val is not None and key in other.mapping and other.mapping[key] is not None:
                other_val = other.mapping[key]
                if val == other_val:
                    continue
                if tree is not None and isinstance(val, int) and isinstance(other_val, int):
                    if tree.structurally_equal(val, other_val):
                        continue
                logger.trace(f"Environment merge conflict on key '{key}': {val} vs {other_val}")
                return None

        merged = self.mapping.copy()
        for key, val in other.mapping.items():
            if val is not None:
                if key not in merged or merged[key] is None:
                    merged[key] = val
            elif key not in merged:
                merged[key] = val
        return self._create(merged)

    def bind(self, key: str, value: Any) -> Environment:
        new_mapping = self.mapping.copy()
        new_mapping[key] = value
        return self._create(new_mapping)

    def update(self, other: Environment | Mapping[str, Any]) -> Environment:
        new_mapping = self.mapping.copy()
        if isinstance(other, Environment):
            new_mapping.update(other.mapping)
        else:
            new_mapping.update(other)
        return self._create(new_mapping)

    def join(self, other: Environment | Mapping[str, Any]) -> Environment:
        new_mapping = self.mapping.copy()
        other_mapping = other.mapping if isinstance(other, Environment) else other
        for key, value in other_mapping.items():
            if value is not None:
                new_mapping[key] = value
        return self._create(new_mapping)

    def copy(self) -> Environment:
        return self._create(self.mapping.copy())

    def get(self, key: str, default: Any = None) -> Any:
        return self.mapping.get(key, default)

    def items(self) -> ItemsView[str, Any]:
        return self.mapping.items()

    def keys(self) -> KeysView[str]:
        return self.mapping.keys()

    def values(self) -> ValuesView[Any]:
        return self.mapping.values()

    def __getitem__(self, key: str) -> Any:
        return self.mapping[key]

    def __contains__(self, key: object) -> bool:
        return key in self.mapping

    def __iter__(self) -> Iterator[str]:
        return iter(self.mapping)

    def __len__(self) -> int:
        return len(self.mapping)

    def __eq__(self, other: object) -> bool:
        if isinstance(other, Environment):
            return self.mapping == other.mapping
        if isinstance(other, Mapping):
            return self.mapping == other
        return False

    def __hash__(self) -> int:
        h = self._cached_hash
        if h is None:
            items: list[tuple[str, int]] = []
            for k in sorted(self.mapping.keys()):
                v = self.mapping[k]
                try:
                    vh = hash(v)
                except TypeError:
                    vh = id(v)
                items.append((k, vh))
            h = hash(tuple(items))
            object.__setattr__(self, "_cached_hash", h)
        return h

    @staticmethod
    def _format_val(n: object) -> str | None:
        if n is None:
            return None
        if hasattr(n, "getText"):
            return str(n.getText())
        return str(n)

    def __str__(self) -> str:
        pretty_mapping = {v: self._format_val(n) for v, n in self.mapping.items()}
        return f"Environment({pretty_mapping})"

    def __repr__(self) -> str:
        pretty_mapping = {v: self._format_val(n) for v, n in self.mapping.items()}
        return f"Environment({pretty_mapping!r})"


__all__ = ["Configuration", "Environment"]
