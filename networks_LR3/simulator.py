"""Сквозная передача GBN и SR в сети с динамической маршрутизацией."""
import argparse
from dataclasses import dataclass
from heapq import heappop, heappush
from itertools import count
from random import Random

from arq import Receiver, Sender
from routing import Network

# Сначала меняется сеть, затем принимаются пакеты и лишь потом истекают таймеры.
PRIORITY = {"change": 0, "update": 1, "hop": 2, "timeout": 3}
INTERVAL = 10
CONVERGENCE = 2


@dataclass(frozen=True)
class Result:
    complete: bool
    delivered: int
    ticks: int
    attempts: int
    repeats: int
    data_drops: int
    ack_drops: int
    failures: int
    repairs: int


class Simulation:
    def __init__(self, protocol, topology="ring", routers=5, source=1, destination=None,
                 packets=80, window=4, timeout=16, loss=5, failure=0, recovery=40,
                 seed=1, limit=50000, trace=False, demo=False):
        if protocol not in ("gbn", "sr"):
            raise ValueError("Укажите gbn или sr.")
        if min(packets, window, timeout, limit) < 1:
            raise ValueError("Число пакетов, окно, тайм-аут и предел времени должны быть положительными.")
        if not all(0 <= p <= 100 for p in (loss, failure, recovery)):
            raise ValueError("Вероятности задаются в процентах от 0 до 100.")
        self.network = Network(topology, routers)
        self.source = source
        self.dest = routers if destination is None else destination
        if source == self.dest or source not in self.network.routers or self.dest not in self.network.routers:
            raise ValueError("Нужны два разных узла с номерами от 1 до числа маршрутизаторов.")
        self.now = 0
        self.trace = trace
        self.limit = limit
        self.events = []
        self.order = count()
        self.loss = loss / 100
        self.failure = failure / 100
        self.recovery = recovery / 100
        # Одинаковая временная шкала отказов для обоих протоколов при общем seed.
        self.link_rng = Random(seed)
        self.packet_rng = Random(seed ^ 0xA712)
        self.attempts = 0
        self.failures = 0
        self.repairs = 0
        self.drops = {"DATA": 0, "ACK": 0}
        self.blocks = tuple(f"Блок {i}" for i in range(packets))
        self.sender = Sender(protocol, window, self.blocks, timeout, self, self.schedule)
        self.receiver = Receiver(protocol, window)
        if demo:
            self.schedule(5, "change", ((1, 5), False))
            self.schedule(22, "change", ((1, 5), True))
        elif failure:
            self.schedule(INTERVAL, "change", None)

    def log(self, text):
        if self.trace:
            print(f"t={self.now:5d}  {text}")

    def schedule(self, delay, kind, payload):
        heappush(self.events, (self.now + delay, PRIORITY[kind], next(self.order), kind, payload))

    def change(self, forced):
        if forced is None:
            changes = []
            for edge, link in self.network.links.items():
                probability = self.failure if link.up else self.recovery
                if self.link_rng.random() < probability:
                    changes.append((edge, not link.up))
            self.schedule(INTERVAL, "change", None)
        else:
            changes = [forced]
        for edge, up in changes:
            self.network.links[edge].up = up
            self.failures += int(not up)
            self.repairs += int(up)
            self.log(f"R{edge[0]}–R{edge[1]} " + ("восстановлен" if up else "разорван"))
        if changes:
            self.schedule(CONVERGENCE, "update", None)

    def log_route(self):
        if not self.trace:
            return
        node = self.source
        path = [node]
        while node != self.dest:
            route = self.network.routers[node].table.get(self.dest)
            if route is None:
                self.log(f"Пути из R{self.source} в R{self.dest} нет")
                return
            node = route.next_hop
            path.append(node)
        self.log("Маршрут DATA: " + " → ".join(f"R{n}" for n in path))

    def send(self, number, payload):
        self.attempts += 1
        self.forward(self.source, "DATA", number, payload, 0)

    def acknowledge(self, number):
        if number is not None:
            self.forward(self.dest, "ACK", number, None, 0)

    def drop(self, kind, number, reason):
        self.drops[kind] += 1
        self.log(f"{kind} {number} потерян ({reason})")

    def forward(self, node, kind, number, payload, hops):
        target = self.dest if kind == "DATA" else self.source
        if node == target:
            if self.trace:
                self.log(f"{kind} {number} принят в R{node}")
            if kind == "DATA":
                self.acknowledge(self.receiver.receive(number, payload))
            else:
                self.sender.acknowledge(number)
            return

        route = self.network.routers[node].table.get(target)
        if route is None or hops >= 2 * len(self.network.routers):
            self.drop(kind, number, "нет пути или исчерпан лимит переходов")
            return
        neighbor = route.next_hop
        edge = tuple(sorted((node, neighbor)))
        if not self.network.links[edge].up:
            self.drop(kind, number, "канал разорван")
            return
        if self.trace:
            self.log(f"{kind} {number}: R{node} → R{neighbor}")
        self.schedule(1, "hop", (edge, neighbor, kind, number, payload, hops + 1))

    def arrive(self, edge, node, kind, number, payload, hops):
        if not self.network.links[edge].up:
            self.drop(kind, number, "разрыв в пути")
        elif self.packet_rng.random() < self.loss:
            self.drop(kind, number, "случайная потеря")
        else:
            self.forward(node, kind, number, payload, hops)

    def run(self):
        self.log_route()
        self.sender.refill()
        while self.sender.base < len(self.blocks):
            self.now, _, _, kind, payload = heappop(self.events)
            if self.now > self.limit:
                self.now = self.limit
                break
            if kind == "hop":
                self.arrive(*payload)
            elif kind == "timeout":
                number, token = payload
                if self.trace and self.sender.timers.get(number) == token:
                    self.log(f"Тайм-аут DATA {number}")
                self.sender.expire(number, token)
            elif kind == "change":
                self.change(payload)
            else:
                self.network.converge()
                self.log_route()
        complete = self.sender.base == len(self.blocks)
        received = tuple(self.receiver.delivered)
        if received != self.blocks[:len(received)] or (complete and received != self.blocks):
            raise RuntimeError("Нарушены порядок или целостность сообщения.")
        return Result(complete, len(received), self.now, self.attempts,
                      self.attempts - self.sender.next_number, self.drops["DATA"],
                      self.drops["ACK"], self.failures, self.repairs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protocol", choices=["gbn", "sr", "both"], default="both")
    parser.add_argument("--topology", choices=["line", "ring", "star"], default="ring")
    for name, default in [("routers", 5), ("source", 1), ("destination", None), ("packets", 80),
                          ("window", 4), ("timeout", 16), ("seed", 1), ("limit", 50000)]:
        parser.add_argument("--" + name, type=int, default=default)
    for name, default in [("loss", 5), ("failure", 0), ("recovery", 40)]:
        parser.add_argument("--" + name, type=float, default=default, help="вероятность в процентах")
    parser.add_argument("--trace", action="store_true", help="показать журнал событий")
    parser.add_argument("--demo", action="store_true", help="фиксированный сценарий переключения пути")
    args = vars(parser.parse_args())
    protocol = args.pop("protocol")
    if args["demo"]:
        args = dict(demo=True, trace=True, packets=24, loss=0, timeout=10)
    for name in (["gbn", "sr"] if protocol == "both" else [protocol]):
        try:
            sim = Simulation(name, **args)
        except ValueError as error:
            parser.error(str(error))
        print(f"\n{name.upper()}  R{sim.source} → R{sim.dest}, окно {sim.sender.window}")
        result = sim.run()
        status = "всё подтверждено" if result.complete else "достигнут предел времени"
        print(f"Принято {result.delivered}/{len(sim.blocks)}, {status}. Время: {result.ticks} тактов.")
        print(f"Попыток DATA: {result.attempts}, повторов: {result.repeats}. "
              f"Разрывов: {result.failures}, восстановлений: {result.repairs}.")
        if result.complete:
            print(f"Накладные расходы: {100 * result.repeats / len(sim.blocks):.2f} %")


if __name__ == "__main__":
    main()
