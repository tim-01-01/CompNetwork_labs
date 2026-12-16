"""Учебная модель динамической маршрутизации с базой состояния каналов."""
import argparse
from collections import deque
from dataclasses import dataclass, field
from heapq import heappop, heappush
from itertools import pairwise
from random import Random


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
    inbox: list[tuple[int, str]] = field(default_factory=list)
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


@dataclass(frozen=True)
class Delivery:
    path: tuple[int, ...]
    cost: int
    delivered: bool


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

    def set_link(self, left, right, up):
        self.links[tuple(sorted((left, right)))].up = up
        self.converge()

    def random_step(self, rng, failure, recovery):
        changes = []
        for edge, link in self.links.items():
            probability = failure if link.up else recovery
            if rng.random() < probability:
                link.up = not link.up
                changes.append((*edge, link.up))
        if changes:
            self.converge()
        return changes

    def send(self, source, destination, message):
        if source not in self.routers or destination not in self.routers:
            raise ValueError("Номер маршрутизатора вне сети.")
        node = source
        path = [source]
        visited = {source}
        cost = 0
        while node != destination:
            route = self.routers[node].table.get(destination)
            if route is None or route.next_hop in visited:
                return Delivery(tuple(path), cost, False)
            neighbor = route.next_hop
            link = self.links.get(tuple(sorted((node, neighbor))))
            if link is None or not link.up:
                return Delivery(tuple(path), cost, False)
            cost += link.cost
            path.append(neighbor)
            visited.add(neighbor)
            node = neighbor
        self.routers[node].inbox.append((source, message))
        return Delivery(tuple(path), cost, True)


def print_state(network, source, destination, message, show_tables):
    result = network.send(source, destination, message)
    if result.delivered:
        path = " -> ".join(f"R{node}" for node in result.path)
        print(f"  Маршрут: {path}; стоимость {result.cost}; доставлено: {message!r}")
    else:
        print(f"  R{destination} недостижим из R{source}.")
    if show_tables:
        print("  Узел (DR) | Назначение: следующий узел / стоимость")
        for node, router in network.routers.items():
            routes = [
                f"R{other}: R{router.table[other].next_hop}/{router.table[other].cost}"
                if other in router.table else f"R{other}: недостижим"
                for other in network.routers if other != node
            ]
            print(f"  R{node} (R{router.coordinator}) | " + "; ".join(routes))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--topology", choices=("line", "ring", "star"), default="ring")
    parser.add_argument("--routers", type=int, default=5)
    parser.add_argument("--source", type=int, default=1)
    parser.add_argument("--destination", type=int)
    parser.add_argument("--message", default="Проверка связи")
    parser.add_argument("--steps", type=int, default=8)
    parser.add_argument("--failure", type=float, default=0.20, help="Вероятность разрыва за раунд")
    parser.add_argument("--recovery", type=float, default=0.35, help="Вероятность восстановления за раунд")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--tables", action="store_true", help="Печатать таблицы всех маршрутизаторов")
    parser.add_argument("--demo", action="store_true", help="Показать разрыв и восстановление ребра на каждой топологии")
    args = parser.parse_args()
    if args.routers < 3 or args.steps < 0:
        parser.error("Нужно не менее трёх маршрутизаторов и неотрицательное число раундов.")
    if not (0 <= args.failure <= 1 and 0 <= args.recovery <= 1):
        parser.error("Вероятности должны лежать в диапазоне от 0 до 1.")

    if args.demo:
        for topology in ("line", "ring", "star"):
            network = Network(topology, args.routers)
            edge = (1, 2) if topology == "line" else (1, args.routers)
            print(f"\n{topology} | исходное состояние")
            print_state(network, 1, args.routers, args.message, args.tables)
            for up in (False, True):
                network.set_link(*edge, up)
                state = "восстановлен" if up else "разорван"
                print(f"Канал R{edge[0]}-R{edge[1]} {state}")
                print_state(network, 1, args.routers, args.message, args.tables)
        return

    destination = args.routers if args.destination is None else args.destination
    if not (1 <= args.source <= args.routers and 1 <= destination <= args.routers):
        parser.error("Источник и получатель должны быть номерами маршрутизаторов сети.")
    network = Network(args.topology, args.routers)
    rng = Random(args.seed)
    print(f"{args.topology} | раунд 0: исходное состояние")
    print_state(network, args.source, destination, args.message, args.tables)
    for step in range(1, args.steps + 1):
        changes = network.random_step(rng, args.failure, args.recovery)
        description = ", ".join(
            f"R{left}-R{right} {'восстановлен' if up else 'разорван'}"
            for left, right, up in changes
        )
        print(f"Раунд {step}: {description or 'без изменений'}")
        print_state(network, args.source, destination, args.message, args.tables)


if __name__ == "__main__":
    main()
