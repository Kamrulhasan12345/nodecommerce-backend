import numpy as np
import structlog

logger = structlog.get_logger()

EVAPORATION_RATE = 0.1
NUM_ANTS = 20
NUM_ITERATIONS = 50
ALPHA = 1.0
BETA = 2.0


class ACOEngine:
    def __init__(
        self,
        num_ants: int = NUM_ANTS,
        num_iterations: int = NUM_ITERATIONS,
        evaporation_rate: float = EVAPORATION_RATE,
        alpha: float = ALPHA,
        beta: float = BETA,
    ):
        self.num_ants = num_ants
        self.num_iterations = num_iterations
        self.evaporation_rate = evaporation_rate
        self.alpha = alpha
        self.beta = beta

    def solve_global(self, cost_matrix: np.ndarray) -> tuple[list[int], float]:
        n = cost_matrix.shape[0]
        if n == 0:
            return [], 0.0
        tau = np.ones((n, n)) * 0.1
        np.fill_diagonal(tau, 0)
        best_path: list[int] = []
        best_cost = float("inf")
        for iteration in range(self.num_iterations):
            paths, costs = self._ant_walk(tau, cost_matrix, n)
            for path, cost in zip(paths, costs):
                if cost < best_cost:
                    best_cost = cost
                    best_path = path
            if best_cost < float("inf"):
                deposit = 1.0 / best_cost if best_cost > 0 else 1.0
                for i in range(len(best_path) - 1):
                    tau[best_path[i], best_path[i + 1]] += deposit
            tau *= 1.0 - self.evaporation_rate
            tau = np.maximum(tau, 1e-10)
        return best_path, best_cost

    def solve_local(
        self, cost_matrix: np.ndarray, source_index: int
    ) -> tuple[list[int], float]:
        n = cost_matrix.shape[0]
        if n == 0:
            return [source_index], 0.0
        tau = np.ones((n, n)) * 0.1
        np.fill_diagonal(tau, 0)
        tau[:, source_index] = 0
        best_path: list[int] = [source_index]
        best_cost = float("inf")
        for iteration in range(self.num_iterations):
            paths, costs = self._ant_walk_from_source(tau, cost_matrix, n, source_index)
            for path, cost in zip(paths, costs):
                if cost < best_cost:
                    best_cost = cost
                    best_path = path
            if best_cost < float("inf"):
                deposit = 1.0 / best_cost if best_cost > 0 else 1.0
                for i in range(len(best_path) - 1):
                    tau[best_path[i], best_path[i + 1]] += deposit
            tau *= 1.0 - self.evaporation_rate
            tau = np.maximum(tau, 1e-10)
        return best_path, best_cost

    def _ant_walk(
        self,
        tau: np.ndarray,
        cost_matrix: np.ndarray,
        n: int,
        source: int | None = None,
    ) -> tuple[list[list[int]], list[float]]:
        def _walk(start: int) -> tuple[list[int], float]:
            visited = [start]
            total_cost = 0.0
            for _step in range(n - 1):
                current = visited[-1]
                unvisited = [j for j in range(n) if j not in visited]
                if not unvisited:
                    break
                probs = self._calc_probs(tau, cost_matrix, current, unvisited)
                probs_sum = sum(probs)
                if probs_sum == 0:
                    next_node = int(np.random.choice(unvisited))
                else:
                    probs = [p / probs_sum for p in probs]
                    next_node = int(np.random.choice(unvisited, p=probs))
                step_cost = cost_matrix[current, next_node]
                if not np.isinf(step_cost):
                    total_cost += step_cost
                visited.append(next_node)
            return visited, total_cost

        all_paths: list[list[int]] = []
        all_costs: list[float] = []
        for _ in range(self.num_ants):
            start = source if source is not None else int(np.random.randint(0, n))
            visited, total_cost = _walk(start)
            if source is None and len(visited) > 1:
                return_cost = cost_matrix[visited[-1], visited[0]]
                if not np.isinf(return_cost):
                    total_cost += return_cost
            all_paths.append(visited)
            all_costs.append(total_cost if total_cost > 0 else float("inf"))
        return all_paths, all_costs

    def _ant_walk_from_source(
        self, tau: np.ndarray, cost_matrix: np.ndarray, n: int, source: int
    ) -> tuple[list[list[int]], list[float]]:
        return self._ant_walk(tau, cost_matrix, n, source=source)

    def _calc_probs(
        self,
        tau: np.ndarray,
        cost_matrix: np.ndarray,
        current: int,
        unvisited: list[int],
    ) -> list[float]:
        probs = []
        for j in unvisited:
            if np.isinf(cost_matrix[current, j]):
                probs.append(0.0)
            else:
                p = (tau[current, j] ** self.alpha) * (
                    (1.0 / cost_matrix[current, j]) ** self.beta
                )
                probs.append(p)
        return probs

    def compute_pheromone_deposit(self, path_cost: float) -> float:
        return 1.0 / path_cost if path_cost > 0 else 0.0
