"""Учебная модель динамической маршрутизации с базой состояния каналов."""
from collections import deque
from dataclasses import dataclass, field
from heapq import heappop, heappush
from itertools import pairwise


@dataclass(frozen=True)
class Route:
    cost: int
    next_hop: int


@dataclass
class Router:
    number: int
    neighbors: dict[int, int] = field(default_factory=dict)
    database: dict[int, dict[int, int]] = field(default_factory=dict)
    table: dict[int, Route] = field(default_factory=dict)
    coordinator: int | None = None

    def calculate_routes(self):
        """Алгоритм Дейкстры по локальной базе состояния каналов."""
        self.table.clear()
        queue = [(0, self.number, self.number)]
        settled = set()
        while queue:
            cost, node, first_hop = heappop(queue)
            if node in settled:
                continue
            settled.add(node)
            if node != self.number:
                self.table[node] = Route(cost, first_hop)
            for neighbor, weight in self.database[node].items():
                if neighbor not in settled:
                    hop = neighbor if node == self.number else first_hop
                    heappush(queue, (cost + weight, neighbor, hop))


@dataclass
class Link:
    cost: int = 1
    up: bool = True


class Network:
    def __init__(self, topology, size):
        if topology not in {"line", "ring", "star"} or size < 3:
            raise ValueError("Нужна топология line, ring или star и минимум три маршрутизатора.")
        self.routers = {i: Router(i) for i in range(1, size + 1)}
        if topology == "star":
            edges = [(1, i) for i in range(2, size + 1)]
        else:
            edges = list(pairwise(self.routers))
            if topology == "ring":
                edges.append((1, size))
        self.links = {tuple(sorted(edge)): Link() for edge in edges}
        self.converge()

    def converge(self):
        """Обмен HELLO, сбор объявлений и рассылка базы в каждой компоненте."""
        hello = {i: {} for i in self.routers}
        for (left, right), link in self.links.items():
            if link.up:
                # Каждый конец получает HELLO от другого конца канала.
                hello[left][right] = link.cost
                hello[right][left] = link.cost
        for node, router in self.routers.items():
            router.neighbors = hello[node]

        visited = set()
        for leader in self.routers:
            if leader in visited:
                continue
            # В порядке возрастания ID первый узел компоненты становится DR.
            # Обход HELLO-соседей строит дерево доставки служебных сообщений.
            parents = {leader: None}
            pending = deque([leader])
            visited.add(leader)
            while pending:
                node = pending.popleft()
                for neighbor in self.routers[node].neighbors:
                    if neighbor not in visited:
                        visited.add(neighbor)
                        parents[neighbor] = node
                        pending.append(neighbor)

            reports = {node: {node: self.routers[node].neighbors.copy()} for node in parents}
            for node in reversed(parents):
                parent = parents[node]
                if parent is not None:
                    reports[parent].update(reports[node])

            for node, parent in parents.items():
                router = self.routers[node]
                topology = reports[leader] if parent is None else self.routers[parent].database
                router.database = {origin: neighbors.copy() for origin, neighbors in topology.items()}
                router.coordinator = leader
                router.calculate_routes()
