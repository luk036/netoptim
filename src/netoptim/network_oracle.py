"""Negative-cycle feasibility oracle for parametric network problems.

:class:`NetworkOracle` turns each edge weight into a graph arc and searches for
a negative cycle with Howard's algorithm (from :mod:`digraphx`).  A negative
cycle certifies that the current iterate ``x`` is infeasible, i.e. that no node
potentials ``u`` satisfy ``u[j] - u[i] <= oracle(edge, x)`` on every arc.  For
the most critical cycle (the one with the smallest mean weight) it emits the
cutting plane ``(g, h)`` with ``g = -sum(grad(edge, x))`` and
``h = -sum(weight(edge))``, following the ellipsoid convention
``g^T (x - xc) + h <= 0``.
"""

from typing import Any, Callable, Dict, Optional, Tuple, Union

from digraphx.neg_cycle import NegCycleFinder
from ellalgo.ell_typing import OracleFeas

from ._typing import Cut, Dist, EdgeOracle

Graph = Dict[Any, Dict[Any, Union[Dict[str, Any], Tuple[Any, Any]]]]
"""A directed graph represented as an adjacency dictionary.

The outer dict maps each node to a dict of its neighbors.
Each neighbor maps to either a dict of edge attributes (e.g., {'w': weight})
or a tuple of (source, target) edge information.
"""


def _bound_eval(oracle: EdgeOracle, x: Any) -> Callable[[Any], float]:
    def weight(edge: Any) -> float:
        return oracle.eval(edge, x)

    return weight


class NetworkOracle(OracleFeas[Any]):
    """Oracle for Parametric Network Problem:

    The `NetworkOracle` class represents an oracle for solving a parametric network problem, where the
    goal is to find values for variables `x` and `u` that satisfy certain constraints.

    .. svgbob::

        (u_i) ------ w(i,j) ------> (u_j)

        u_j - u_i <= w(i,j)

    |   find    x, u
    |   s.t.    u[j] − u[i] ≤ oracle(edge, x)
    |           ∀ edge(i, j) ∈ E

    Examples:
        >>> from unittest.mock import Mock
        >>> gra = {
        ...     "v1": {"v2": {"w": 3}, "v3": {"w": 4}},
        ...     "v2": {"v1": {"w": -2}, "v3": {"w": 1}},
        ...     "v3": {"v1": {"w": -3}, "v2": {"w": -2}},
        ... }
        >>> dist = {"v1": 0.0, "v2": 0.0, "v3": 0.0}
        >>> oracle = Mock()
        >>> oracle.eval.side_effect = lambda e, x: e["w"] - x
        >>> oracle.grad.side_effect = lambda e, x: -1
        >>> network = NetworkOracle(gra, dist, oracle)
        >>> network.assess_feas(1)
        (2, 3)
    """

    def __init__(self, gra: Graph, dist: Dist, oracle: EdgeOracle) -> None:
        """
        Initialize the network oracle with a graph, node potentials, and an edge oracle.

        :param gra: The directed graph represented as an adjacency dictionary
            mapping each node to its neighbors and edge attributes.
        :param dist: The initial node potentials, as a mapping or an indexable
            sequence of one starting value per node.
        :param oracle: The oracle object that provides `eval(edge, x)` and
            `grad(edge, x)` methods for evaluating edge weights and their
            subgradients at a given iterate x.
        """
        # NegCycleFinder indexes the potentials by node; both mappings and
        # indexable sequences (e.g. lists used by OptScalingOracle) work here.
        self._dist: Any = dist
        self._oracle = oracle
        self._ncf: NegCycleFinder[Any, Any, float] = NegCycleFinder(gra)

    def update(self, t: float) -> None:
        """Update the oracle with the best-so-far optimal value.

        This method notifies the underlying oracle about the current best
        feasible solution value, which may be used to refine cutting planes.

        Args:
            t: The best-so-far optimal value to update the oracle with.

        Examples:
            >>> from unittest.mock import Mock
            >>> oracle = Mock()
            >>> net = NetworkOracle({0: {1: (0, 1)}}, {0: 0.0, 1: 0.0}, oracle)
            >>> net.update(3.5)
            >>> oracle.update.assert_called_once_with(3.5)
        """
        self._oracle.update(t)

    def assess_feas(self, x: Any) -> Optional[Cut]:
        """Assess feasibility and generate a cutting plane if infeasible.

        This method implements the feasibility oracle for the parametric
        network problem. It searches for negative cycles in the graph
        using Howard's algorithm. If a negative cycle exists, it returns
        a cutting plane (gradient, intercept) to cut off the infeasible point.
        When several cycles are found, the one with the smallest mean weight is
        used, since it is the most critical certificate.

        Args:
            x: The current iterate value to assess for feasibility.

        Returns:
            A Cut tuple (gradient, intercept) if the point is infeasible
            (negative cycle exists), or None if feasible.
        """

        oracle = self._oracle
        # type-level check against FastEdgeOracle's hook so unittest.mock.Mock
        # auto-attributes are not mistaken for it
        if hasattr(type(oracle), "make_weight_fn"):
            get_weight = getattr(oracle, "make_weight_fn")(x)
        else:
            get_weight = _bound_eval(oracle, x)

        best: Optional[Cut] = None
        best_ratio = float("inf")
        for cycle in self._ncf.howard(self._dist, get_weight):
            weight_sum = sum(get_weight(edge) for edge in cycle)
            ratio = weight_sum / len(cycle)
            if ratio < best_ratio:
                best_ratio = ratio
                best = (-sum(oracle.grad(edge, x) for edge in cycle), -weight_sum)
        return best
