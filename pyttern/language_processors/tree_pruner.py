"""Tree pruner interfaces and re-exports for language processors."""

from __future__ import annotations

from ..pytternfsm.generic_tree_pruner import GenericTreePruner
from ..pytternfsm.java.tree_pruner import TreePruner as JavaTreePruner
from ..pytternfsm.python.tree_pruner import TreePruner as PythonTreePruner
from .type_annotation_pruner import TypeAnnotationPruner

TreePruner = PythonTreePruner

__all__ = [
    "GenericTreePruner",
    "JavaTreePruner",
    "PythonTreePruner",
    "TreePruner",
    "TypeAnnotationPruner",
]
