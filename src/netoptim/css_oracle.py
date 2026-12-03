"""Multi-parameter clock-skew scheduling oracle.

Wraps Howard's negative-cycle finder as a separation oracle for the
two-parameter (clock period, uniform slack margin) ratio problem, driven by the
ellipsoid method (:func:`ellalgo.cutting_plane.cutting_plane_optim`).
"""

from typing import Any, Dict, Optional, Tuple

import numpy as np
from digraphx.neg_cycle import NegCycleFinder
from ellalgo.ell_typing import OracleOptim

from ._typing import GRAD_RATIO, Arr, Cut

_GRAD_TCP = np.array([-1.0, 0.0])
_GRAD_BETA = np.array([0.0, -1.0])


class ClockScheduleOracle(OracleOptim[Arr]):
    """Oracle for minimum-period / maximum-margin clock skew scheduling.

    Solves ``min TCP / beta`` subject to the timing constraint graph being
    feasible at period ``TCP`` and uniform slack margin ``beta``.  This is the
    EVEN-style problem; a probability-level yield model would replace ``beta``
    by the corresponding delay quantile.  Setup and hold times are taken as
    zero, so they should be folded into the edge ``delay``.  The iterate is
    ``x = (TCP, beta)``; the timing constraint graph is given as an
    adjacency mapping whose edges carry ``{"type": "s"|"h", "delay": d}``.
    A negative cycle, if any, supplies the separating cutting plane.

    Examples:
        >>> import numpy as np
        >>> gra = {"a": {"b": {"delay": 1, "type": "s"}},
        ...        "b": {"a": {"delay": 1, "type": "h"}}}
        >>> oracle = ClockScheduleOracle(gra, {"a": 0.0, "b": 0.0})
        >>> cut, value = oracle.assess_optim(np.array([2.0, 0.5]), float("inf"))
        >>> cut[0].tolist(), cut[1], float(value)
        ([1.0, -1.0], 0.0, 4.0)
        >>> oracle.assess_optim(np.array([-1.0, 1.0]), float("inf"))[0][0].tolist()
        [-1.0, 0.0]
        >>> oracle.assess_optim(np.array([1.0, 0.0]), float("inf"))[0][0].tolist()
        [0.0, -1.0]
        >>> float(oracle.assess_optim(np.array([10.0, 1.0]), 0.0)[0][1])
        10.0

        A negative timing cycle yields a separating plane:

        >>> gra2 = {"a": {"b": {"delay": 1, "type": "s"}},
        ...         "b": {"a": {"delay": 1, "type": "s"}}}
        >>> oracle2 = ClockScheduleOracle(gra2, {"a": 0.0, "b": 0.0})
        >>> cut, value = oracle2.assess_optim(np.array([0.5, 0.1]), float("inf"))
        >>> cut[0].tolist(), float(cut[1]), value
        ([-2.0, 2.0], 1.2, None)
    """

    def __init__(self, gra: Any, dist: Dict[Any, float]) -> None:
        """Initialize the oracle.

        Args:
            gra: The timing constraint graph (adjacency mapping).
            dist: Initial node potentials, mutated in place by the
                negative-cycle search.
        """
        self._finder: NegCycleFinder[Any, Any, float] = NegCycleFinder(gra)
        self._dist = dist

    def assess_optim(self, xc: Arr, gamma: float) -> Tuple[Cut, Optional[float]]:
        """Assess optimality and return a cutting plane if suboptimal.

        Args:
            xc: The current iterate ``(TCP, beta)``.
            gamma: Best-so-far value of ``TCP / beta``.

        Returns:
            ``(cut, value)`` where ``value`` is ``TCP / beta`` at optimality,
            or ``None`` if a cutting plane was produced.
        """
        TCP, beta = xc
        if TCP < 0.0:
            return (_GRAD_TCP.copy(), -TCP), None
        # The objective TCP / beta is only defined for positive beta, so cut
        # off the degenerate/non-positive-margin half-space directly. This also
        # avoids inf * 0 -> nan and a later ZeroDivisionError.
        if beta <= 0.0:
            return (_GRAD_BETA.copy(), -beta), None
        if (fj := TCP - gamma * beta) > 0.0:
            return (np.array([1.0, -gamma]), fj), None

        def get_weight(e: Dict[str, Any]) -> float:
            return TCP - e["delay"] - beta if e["type"] == "s" else e["delay"] - beta

        for cycle in self._finder.howard(self._dist, get_weight):
            f = -sum(get_weight(e) for e in cycle)
            g = np.array(
                [-sum(1.0 if e["type"] == "s" else 0.0 for e in cycle), len(cycle)]
            )
            return (g, f), None

        return (GRAD_RATIO.copy(), 0.0), TCP / beta
