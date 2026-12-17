"""Core pattern matching execution engine simulating Pushdown Automata over `TreeArena`."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ..pytternfsm.python.match_set import Match, MatchSet
from ..treesitter.tree_arena import NodeId, TreeArena
from .configuration import Configuration, Environment
from .pda.PDA import PDA
from .pda.PDA_alphabets import NavigationAlphabet, StackAlphabet
from .pda.transition import CallTransition, NamedTransition, NodeTransition, Transition

if TYPE_CHECKING:
    from ..language_processors.base_processor_interface import BaseProcessor
    from ..subpattern.catalog import SubPatternCatalog


def _stack_to_str(symbols: str | list[StackAlphabet]) -> str:
    if isinstance(symbols, str):
        return symbols
    if not symbols:
        return ""
    return "".join(s.value for s in symbols)


class Matcher:
    """Pushdown Automaton execution engine for structural CST matching over `TreeArena`."""

    def __init__(
        self,
        pda: PDA | dict[str, PDA],
        tree: TreeArena,
        parse_tree_root: NodeId | None = None,
        catalog: SubPatternCatalog | None = None,
        processor: BaseProcessor | None = None,
    ) -> None:
        if isinstance(pda, dict):
            self.pda: PDA = pda.get("__main__", next(iter(pda.values())))
        else:
            self.pda = pda
        self.tree: TreeArena = tree
        self.parse_tree_root: NodeId = tree.root if parse_tree_root is None else parse_tree_root
        self.catalog: SubPatternCatalog | None = catalog
        self.processor: BaseProcessor | None = processor
        self.configurations: list[Configuration] = []
        self.match_set: MatchSet = MatchSet()
        self.n_step: int = 0
        self.trace_enabled: bool = False
        self.trace: list[dict[str, Any]] = []
        self.wrap_bindings: bool = True

    @classmethod
    def match(
        cls,
        pda: PDA | dict[str, PDA],
        tree: TreeArena,
        stop_at_first: bool = False,
        initial_bindings: Environment | dict[str, Any] | None = None,
        catalog: SubPatternCatalog | None = None,
        parse_tree_root: NodeId | None = None,
        wrap_bindings: bool = True,
        processor: BaseProcessor | None = None,
    ) -> MatchSet:
        """Run PDA simulation starting at `parse_tree_root` and return all recorded matches."""
        matcher = cls(
            pda,
            tree,
            parse_tree_root=parse_tree_root,
            catalog=catalog,
            processor=processor,
        )
        matcher.wrap_bindings = wrap_bindings
        init_env = (
            Environment.from_dict(initial_bindings) if initial_bindings is not None else None
        )
        matcher.start(init_env)
        while matcher.configurations:
            matcher.step()
            if stop_at_first and matcher.match_set.count() > 0:
                break
        return matcher.match_set

    @classmethod
    def match_with_trace(
        cls,
        pda: PDA | dict[str, PDA],
        tree: TreeArena,
        catalog: SubPatternCatalog | None = None,
        parse_tree_root: NodeId | None = None,
        processor: BaseProcessor | None = None,
    ) -> tuple[MatchSet, tuple[str, int], list[dict[str, Any]], int]:
        """Run PDA simulation with step-by-step tracing enabled."""
        matcher = cls(
            pda,
            tree,
            parse_tree_root=parse_tree_root,
            catalog=catalog,
            processor=processor,
        )
        matcher.trace_enabled = True
        matcher.start(None)
        if matcher.configurations:
            first = matcher.configurations[-1]
            initial_state_info = (str(first.state), first.node_id)
        else:
            initial_state_info = (str(matcher.pda.initial_state), matcher.parse_tree_root)
        while matcher.configurations:
            matcher.step()
        return (matcher.match_set, initial_state_info, matcher.trace, matcher.n_step)

    def start(self, initial_bindings: Environment | None = None) -> None:
        mapping: dict[str, Any] = {name: None for name in self.pda.named_wildcards}
        if initial_bindings is not None:
            for k, v in initial_bindings.items():
                mapping[k] = v
        self.configurations.append(
            Configuration(
                state=self.pda.initial_state,
                node_id=self.parse_tree_root,
                stack="",
                environment=Environment.from_dict(mapping),
                history=[],
            )
        )

    def step(self) -> None:
        if not self.configurations:
            return

        current_config = self.configurations.pop()
        current_fsm = current_config.state
        current_node = current_config.node_id
        stack = current_config.stack
        variables = current_config.environment
        history = current_config.history

        trace_idx: int | None = None
        if self.trace_enabled:
            n = self.tree.nodes[current_node]
            code_pos = (
                [n.start_line, n.start_col, n.end_line, n.end_col]
                if n.end_byte > n.start_byte
                else []
            )
            trace_idx = len(self.trace)
            self.trace.append(
                {
                    "state": [str(current_fsm), current_node],
                    "matches": [[str(s), nid] for s, nid in history],
                    "match": False,
                    "variables": [
                        f"{k}={self.tree.text(v) if isinstance(v, int) else v}"
                        for k, v in variables.items()
                        if v is not None
                    ],
                    "stack": stack,
                    "code_pos": code_pos,
                }
            )

        transitions = self.pda.transitions.get(current_fsm, ())
        final_state = self.pda.final_states
        tree = self.tree

        for t_idx, transition in enumerate(transitions):
            alpha = _stack_to_str(transition.alpha)
            if alpha:
                if not stack.endswith(alpha):
                    continue
                new_stack = stack[: len(stack) - len(alpha)]
            else:
                new_stack = stack

            beta = _stack_to_str(transition.beta)
            cond = transition.A

            if isinstance(cond, NodeTransition):
                if not self.match_node(tree, current_node, cond):
                    continue
                new_vars: list[tuple[Environment, int]] = [(variables, 0)]
            elif isinstance(cond, NamedTransition):
                var_name = cond.name
                bound_id = variables.get(var_name)
                if bound_id is None:
                    new_vars = [(variables.bind(var_name, current_node), 0)]
                elif isinstance(bound_id, int) and tree.structurally_equal(bound_id, current_node):
                    new_vars = [(variables, 0)]
                else:
                    continue
            elif isinstance(cond, CallTransition):
                new_vars = self._call_subpattern(cond, current_node, variables)
                if not new_vars:
                    continue
            else:
                continue

            if beta:
                new_stack = new_stack + beta

            new_history = list(history)
            if self.trace_enabled:
                new_history.append((current_fsm, current_node))
            else:
                new_history.append((t_idx, current_node))

            for env_vars, skip in reversed(new_vars):
                if transition.q_prime == final_state:
                    if trace_idx is not None:
                        self.trace[trace_idx]["match"] = True
                    recorded_env = (
                        Environment.from_dict(
                            {
                                k: (tree.node_ref(v) if isinstance(v, int) else v)
                                for k, v in env_vars.items()
                            }
                        )
                        if self.wrap_bindings
                        else env_vars
                    )
                    self.match_set.record(
                        Match(
                            n_step=self.n_step,
                            bindings=recorded_env,
                            matches=new_history,
                        )
                    )

                if skip > 0:
                    curr = tree.skip_siblings(current_node, skip)
                    if curr is None:
                        continue
                else:
                    curr = current_node

                next_node = self.get_next_node(curr, transition.t)
                if next_node is None:
                    continue

                self.configurations.append(
                    Configuration(
                        state=transition.q_prime,
                        node_id=next_node,
                        stack=new_stack,
                        environment=env_vars,
                        history=new_history,
                    )
                )

        self.n_step += 1

    def _call_subpattern(
        self,
        transition: CallTransition,
        current_node: NodeId,
        bindings: Environment,
    ) -> list[tuple[Environment, int]]:
        if self.catalog is None:
            return []
        subp = self.catalog.get(transition.subpattern_name)
        if subp is None:
            return []
        from . import subpatterns

        ctx_str = transition.context_type if isinstance(transition.context_type, str) else None
        return subpatterns.call_subpattern(
            subpattern=subp,
            tree=self.tree,
            current_node=current_node,
            caller_env=bindings,
            args=transition.args,
            catalog=self.catalog,
            context_type=ctx_str,
            call_id=transition.call_id,
            processor=self.processor,
        )

    def get_next_node(
        self, node_id: NodeId, movements: list[NavigationAlphabet]
    ) -> NodeId | None:
        curr: NodeId | None = node_id
        tree = self.tree
        root = self.parse_tree_root
        for direction in movements:
            if curr is None:
                return None
            if direction == NavigationAlphabet.RIGHT_SIBLING:
                if curr == root:
                    return None
                curr = tree.right_sibling(curr)
            elif direction == NavigationAlphabet.LEFT_CHILD:
                curr = tree.left_child(curr)
            elif direction == NavigationAlphabet.PARENT:
                if curr == root:
                    return None
                curr = tree.parent(curr)
        return curr

    @staticmethod
    def match_node(tree: TreeArena, node_id: NodeId, cond: NodeTransition) -> bool:
        if not cond.name:
            return True
        n = tree.nodes[node_id]

        if cond.text is not None:
            return n.kind == cond.name and not n.children and n.text.strip() == cond.text

        if n.is_block_end:
            return cond.name == "BlockEnd" and cond.down == 0 and cond.up >= 0

        if n.kind == "<EOF>":
            return cond.name == "<EOF>"

        if not n.is_named:
            return n.text.strip() == cond.name

        child_count = len(n.children)
        return n.kind == cond.name and cond.down <= child_count <= cond.up


__all__ = ["Matcher"]
