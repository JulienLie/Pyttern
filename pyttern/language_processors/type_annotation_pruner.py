"""Type annotation pruner visitor and pruner pipeline for Pyttern."""
from __future__ import annotations

from typing import Any, Sequence

from antlr4 import ParserRuleContext
from antlr4.tree.Tree import ParseTreeVisitor, TerminalNode, Tree

from ..antlr.python import Python3Parser, Python3ParserVisitor


class TypeAnnotationPruner(Python3ParserVisitor):
    """Visitor that prunes Python type annotations from ANTLR parse trees.

    Strips function return types (``-> expr``), parameter type annotations
    (``: expr``), transforms initialized variable annotations (``x: int = 1``
    to ``x = 1``), and converts bare variable annotations (``x: int`` to ``x``).
    """

    def visitChildren(self, node: Any) -> Any:
        """Visit all children of a parse tree node without marking it pruned.

        Args:
            node: The parse tree node whose children should be visited.

        Returns:
            Any: The visited node.
        """
        children = getattr(node, "children", None)
        if children:
            for child in list(children):
                if hasattr(child, "accept"):
                    child.accept(self)
        return node

    def visitFuncdef(self, ctx: Python3Parser.FuncdefContext) -> Any:
        """Prune return type annotation from function definition.

        Args:
            ctx: Function definition rule context.

        Returns:
            Any: The updated function definition context.
        """
        self.visitChildren(ctx)
        arrow = ctx.ARROW()
        ret_expr = ctx.expr()
        if arrow is not None and ctx.children is not None:
            ctx.children = [c for c in ctx.children if c is not arrow and c is not ret_expr]
        return ctx

    def visitTfpdef(self, ctx: Python3Parser.TfpdefContext) -> Any:
        """Prune type annotation from typed parameter definition.

        Args:
            ctx: Typed parameter definition context.

        Returns:
            Any: The updated parameter definition context.
        """
        self.visitChildren(ctx)
        colon = ctx.COLON()
        param_expr = ctx.expr()
        if colon is not None and ctx.children is not None:
            ctx.children = [c for c in ctx.children if c is not colon and c is not param_expr]
        return ctx

    def visitExpr_stmt(self, ctx: Python3Parser.Expr_stmtContext) -> Any:
        """Prune type annotation from annotated assignments and declarations.

        Transforms initialized annotations (``x: int = 1``) into normal assignments
        (``x = 1``), and bare declarations (``x: int``) into expression statements (``x``).

        Args:
            ctx: Expression statement rule context.

        Returns:
            Any: The updated expression statement context.
        """
        self.visitChildren(ctx)
        annassign = ctx.annassign()
        if annassign is not None:
            assign_tok = annassign.ASSIGN()
            target_expr = ctx.testlist_star_expr(0)
            if assign_tok is not None:
                val_expr = annassign.expr(1)
                testlist = Python3Parser.Testlist_star_exprContext(
                    getattr(ctx, "parser", None), parent=ctx, invokingState=-1
                )
                testlist.children = [val_expr]
                val_expr.parentCtx = testlist
                assign_tok.parentCtx = ctx
                ctx.children = [target_expr, assign_tok, testlist]
            else:
                ctx.children = [target_expr]
        return ctx


class TreePrunerPipeline:
    """Ordered pipeline of parse tree visitor passes applied sequentially.

    Attributes:
        pruners: The list of pruner visitors executed in sequence.
    """

    def __init__(self, pruners: Sequence[Any] | None = None) -> None:
        """Initialize the pruner pipeline with an optional sequence of visitors.

        Args:
            pruners: Optional sequence of parse tree visitors.
        """
        self.pruners: list[Any] = list(pruners) if pruners is not None else []

    def add_pruner(self, pruner: Any) -> None:
        """Append a pruner visitor to the end of the pipeline.

        Args:
            pruner: The parse tree visitor to add.
        """
        self.pruners.append(pruner)

    def remove_pruner(self, pruner_cls_or_instance: Any) -> None:
        """Remove matching pruners by class or instance reference.

        Args:
            pruner_cls_or_instance: Class type or instance to remove from the pipeline.
        """
        if isinstance(pruner_cls_or_instance, type):
            self.pruners = [p for p in self.pruners if not isinstance(p, pruner_cls_or_instance)]
        else:
            self.pruners = [p for p in self.pruners if p is not pruner_cls_or_instance]

    def visit(self, tree: ParserRuleContext | Tree) -> ParserRuleContext | Tree:
        """Execute all pipeline pruners in sequence on the given parse tree.

        Args:
            tree: Root parse tree node.

        Returns:
            ParserRuleContext | Tree: The resulting pruned parse tree.
        """
        current_tree = tree
        for pruner in self.pruners:
            current_tree = pruner.visit(current_tree)
        return current_tree


__all__ = ["TreePrunerPipeline", "TypeAnnotationPruner"]
