"""Optimal matrix scaling via the network oracle.

Solves ``min π/ψ`` over the node potentials of a matrix ``|a_ij|`` by reducing
the problem to a parametric network feasibility problem (Orlin & Rothblum,
1985) handled by :class:`~netoptim.network_oracle.NetworkOracle`.
"""

from typing import Any, Callable, Optional, Tuple

import numpy as np  # noqa: F401 - referenced by the doctest examples
from ellalgo.ell_typing import OracleOptim

from ._typing import GRAD_PI, GRAD_PSI, GRAD_RATIO, Arr, Cut, Dist
from .network_oracle import NetworkOracle


def _min_ratio_diff(x0: float, x1: float, aij: float, aji: float) -> float:
    """Return ``min(x0 - aji, aij - x1)`` for the two ratio bounds."""
    d0 = x0 - aji
    d1 = aij - x1
    return d0 if d0 < d1 else d1


class OptScalingOracle(OracleOptim[Arr]):
    """Oracle for Optimal Matrix Scaling

    This example is taken from[Orlin and Rothblum, 1985]

    .. svgbob::

        (u_i) <------ w_ji ------ (u_j)
              ------> w_ij ------

    |    min     π/ψ
    |    s.t.    ψ ≤ u[i] * ``|a_ij|`` * u[j]^{−1} ≤ π,
    |            ∀ (i,j) ∈ E,
    |            π, ψ, u, positive
    """

    class Ratio:
        """Inner class for computing ratio constraints in matrix scaling.

        This class evaluates the constraint
        ``ψ ≤ u[i] * |a_ij| * u[j]^{-1} ≤ π`` by computing the minimum of two
        differences in logarithmic scale.
        """

        def __init__(self, get_cost: Callable[[Any], Tuple[float, float]]) -> None:
            """Initialize the Ratio evaluator.

            Args:
                get_cost: A callable that returns the pair (a_ij, a_ji) of
                    absolute matrix entries for a given edge.
            """
            self._get_cost = get_cost

        def eval(self, edge: Any, x: Arr) -> float:
            """Evaluate the ratio constraint for an edge.

            Computes min(π - a_ji, a_ij - ψ) where x = (π, ψ) in log scale.
            A positive result indicates the constraint is satisfied.

            Args:
                edge: The edge (i, j) to evaluate.
                x: The current iterate (π, ψ) in logarithmic scale.

            Returns:
                The minimum of the two ratio differences.

            Examples:
                >>> ratio = OptScalingOracle.Ratio(lambda edge: (1.0, 3.0))
                >>> ratio.eval("e", np.array([2.0, 0.0]))
                -1.0
            """
            aij, aji = self._get_cost(edge)
            return _min_ratio_diff(float(x[0]), float(x[1]), aij, aji)

        def make_weight_fn(self, x: Arr) -> Callable[[Any], float]:
            """Return a weight evaluator with the iterate's scalars bound once.

            :class:`~netoptim.network_oracle.NetworkOracle` calls this once per
            assessment so the per-edge hot loop avoids repeatedly indexing the
            NumPy iterate ``x``.

            Args:
                x: The current iterate (π, ψ) in logarithmic scale.

            Returns:
                A callable mapping an edge to its ratio weight.
            """
            x0 = float(x[0])
            x1 = float(x[1])
            get_cost = self._get_cost

            def weight(edge: Any) -> float:
                aij, aji = get_cost(edge)
                return _min_ratio_diff(x0, x1, aij, aji)

            return weight

        def grad(self, edge: Any, x: Arr) -> Arr:
            """Compute the subgradient of the ratio constraint.

            Returns a subgradient vector indicating which bound is active:
            - [1.0, 0.0] if the upper bound (π) is active
            - [0.0, -1.0] if the lower bound (ψ) is active

            Args:
                edge: The edge (i, j) to evaluate.
                x: The current iterate (π, ψ) in logarithmic scale.

            Returns:
                A 2-element NumPy array representing the subgradient.

            Examples:
                >>> ratio = OptScalingOracle.Ratio(lambda edge: (1.0, 3.0))
                >>> ratio.grad("e", np.array([2.0, 0.0]))
                array([1., 0.])
                >>> ratio.grad("e", np.array([5.0, 0.0]))
                array([ 0., -1.])
            """
            aij, aji = self._get_cost(edge)
            if x[0] - aji < aij - x[1]:
                return GRAD_PI.copy()
            return GRAD_PSI.copy()

        def update(self, t: float) -> None:
            """No-op hook: matrix scaling has no best-so-far parameter.

            Examples:
                >>> OptScalingOracle.Ratio(lambda edge: (1.0, 1.0)).update(1.5)
            """
            pass

    def __init__(
        self,
        gra: Any,
        dist: Dist,
        get_cost: Callable[[Any], Tuple[float, float]],
    ) -> None:
        """Construct a new OptScalingOracle instance.

        Args:
            gra: The graph structure representing the matrix to be scaled.
                Kept as ``Any`` because third-party graph adapters (e.g.
                ``mywheel.MapAdapter``) are not plain dicts.
            dist: Initial node potentials (one per node), typically zeros.
            get_cost: A callable ``get_cost(edge) -> (a_ij, a_ji)`` that
                returns the pair of absolute matrix entries for an edge.

        Examples:
            >>> from mywheel.map_adapter import MapAdapter
            >>> gra = MapAdapter([[0, 1], [1, 0]])
            >>> dist = [0.0, 0.0]
            >>> def get_cost(edge):
            ...     return 1.0, 1.0
            >>> oracle = OptScalingOracle(gra, dist, get_cost)
            >>> isinstance(oracle._network, NetworkOracle)
            True
        """
        self._network = NetworkOracle(gra, dist, self.Ratio(get_cost))

    def assess_optim(self, xc: Arr, gamma: float) -> Tuple[Cut, Optional[float]]:
        """Assess optimality and return a cutting plane if suboptimal.

        Implements the oracle interface required by ``cutting_plane_optim()``.
        First checks feasibility via the network oracle; if feasible, checks
        whether the current objective value can be improved.

        Args:
            xc: The current iterate (π, ψ) in logarithmic scale.
            gamma: The best-so-far optimal value.

        Returns:
            A tuple ``(cut, value)`` where ``cut`` is a ``(gradient, intercept)``
            pair and ``value`` is either the objective value (if optimal) or
            ``None`` (if a cutting plane was generated).

        Examples:
            >>> from mywheel.map_adapter import MapAdapter
            >>> gra = MapAdapter([{}, {0: (1.0, 1.0)}])
            >>> dist = [0.0, 0.0]
            >>> def get_cost(edge):
            ...     return 1.0, 1.0
            >>> oracle = OptScalingOracle(gra, dist, get_cost)
            >>> x = np.array([0.0, 0.0])
            >>> t = 0.0
            >>> cut, t1 = oracle.assess_optim(x, t)
            >>> cut[0]
            array([ 1., -1.])
            >>> cut[1]
            0.0
            >>> bool(np.isclose(t1, 0.0))
            True

            >>> x = np.array([1.0, 0.0])
            >>> t = 0.0
            >>> cut, t1 = oracle.assess_optim(x, t)
            >>> cut[0]
            array([ 1., -1.])

            An infeasible iterate is cut off by the negative-cycle certificate:

            >>> gra2 = MapAdapter([{1: (1.0, 1.0)}, {0: (1.0, 1.0)}])
            >>> oracle2 = OptScalingOracle(gra2, [0.0, 0.0], get_cost)
            >>> cut, value = oracle2.assess_optim(np.array([-5.0, -5.0]), 0.0)
            >>> float(cut[0][0]), float(cut[1]), value
            (-2.0, 12.0, None)

        See also:
            cutting_plane_optim
        """
        if (cut := self._network.assess_feas(xc)) is not None:
            return cut, None

        s = xc[0] - xc[1]
        g = GRAD_RATIO.copy()
        if (fj := s - gamma) > 0.0:
            return (g, fj), None

        return (g, 0.0), s
