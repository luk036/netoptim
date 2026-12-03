"""Network Flow Optimization Package.

Provides tools for solving parametric network flow problems
using cutting-plane methods and ellipsoid algorithms.
"""

from importlib.metadata import PackageNotFoundError, version  # pragma: no cover
from typing import Any, Optional, Tuple

try:
    # Change here if project is renamed and does not equal the package name
    dist_name = __name__
    __version__ = version(dist_name)
except PackageNotFoundError:  # pragma: no cover
    __version__ = "unknown"
finally:
    del version, PackageNotFoundError

from ellalgo.cutting_plane import cutting_plane_feas, cutting_plane_optim
from ellalgo.ell import Ell
from ellalgo.ell_config import Options

from .css_oracle import ClockScheduleOracle
from .network_oracle import NetworkOracle
from .optscaling_oracle import OptScalingOracle

DEFAULT_TOLERANCE = 1e-10
"""Default convergence tolerance used by the solver facades.

Chosen so the achieved objective error is roughly ``sqrt(tolerance)`` (about
``1e-5``) at a modest iteration count; measured on the project's own graphs,
tightening from ``1e-8`` to ``1e-10`` costs ~10-15 iterations for ~10x accuracy.
:class:`ellalgo.ell_config.Options`' built-in ``1e-20`` is unreachable at double
precision for most scales and only inflates the iteration count. Pass an
explicit ``Options`` to override.
"""

__all__ = [
    "DEFAULT_TOLERANCE",
    "ClockScheduleOracle",
    "NetworkOracle",
    "OptScalingOracle",
    "solve_network_feas",
    "solve_opt_scaling",
]


def _default_options() -> Options:
    """Return solver options tuned to :data:`DEFAULT_TOLERANCE`.

    Examples:
        >>> _default_options().tolerance
        1e-10
    """
    options = Options()
    options.tolerance = DEFAULT_TOLERANCE
    return options


def solve_network_feas(
    oracle: NetworkOracle,
    space: Ell,
    options: Optional[Options] = None,
) -> Tuple[Optional[Any], int]:
    """Solve a parametric network feasibility problem.

    Facade that drives a :class:`NetworkOracle` through the ellipsoid
    cutting-plane method.

    Args:
        oracle: A feasibility oracle (typically a :class:`NetworkOracle`).
        space: The ellipsoid search space, whose center is the starting iterate.
        options: Algorithm control parameters. Defaults to an :class:`Options`
            with :data:`DEFAULT_TOLERANCE`.

    Returns:
        ``(x_best, num_iters)`` as returned by
        :func:`ellalgo.cutting_plane.cutting_plane_feas`.

    Examples:
        >>> from unittest.mock import Mock
        >>> import numpy as np
        >>> gra = {0: {1: (0, 1)}, 1: {0: (1, 0)}}
        >>> edge_oracle = Mock()
        >>> edge_oracle.eval.side_effect = lambda e, x: 1.0
        >>> edge_oracle.grad.side_effect = lambda e, x: 0.0
        >>> net = NetworkOracle(gra, {0: 0.0, 1: 0.0}, edge_oracle)
        >>> x_best, niter = solve_network_feas(net, Ell(10.0, np.array([0.0, 0.0])))
        >>> x_best is not None, niter
        (True, 0)
    """
    return cutting_plane_feas(oracle, space, options or _default_options())


def solve_opt_scaling(
    oracle: OptScalingOracle,
    space: Ell,
    gamma: float = float("inf"),
    options: Optional[Options] = None,
) -> Tuple[Optional[Any], float, int]:
    """Solve an optimal-matrix-scaling problem.

    Facade that drives a :class:`OptScalingOracle` through the ellipsoid
    cutting-plane method.

    Args:
        oracle: An optimality oracle (typically a :class:`OptScalingOracle`).
        space: The ellipsoid search space.
        gamma: Initial best-so-far objective value. Defaults to
            ``float("inf")``, i.e. no incumbent.
        options: Algorithm control parameters. Defaults to an :class:`Options`
            with :data:`DEFAULT_TOLERANCE`.

    Returns:
        ``(x_best, value, num_iters)`` as returned by
        :func:`ellalgo.cutting_plane.cutting_plane_optim`.

    Examples:
        >>> import numpy as np
        >>> from mywheel.map_adapter import MapAdapter
        >>> gra = MapAdapter([{1: (1.0, 1.0)}, {0: (1.0, 1.0)}])
        >>> omega = OptScalingOracle(gra, [0.0, 0.0], lambda e: (1.0, 1.0))
        >>> x_best, value, niter = solve_opt_scaling(
        ...     omega, Ell(10.0, np.array([0.0, 0.0]))
        ... )
        >>> x_best is not None
        True
    """
    return cutting_plane_optim(oracle, space, gamma, options or _default_options())
