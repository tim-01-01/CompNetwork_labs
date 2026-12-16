"""Discrete-event simulation of Go-Back-N and Selective Repeat."""
import argparse
from collections import Counter
from dataclasses import dataclass, field
from heapq import heappop, heappush
from itertools import count
from random import Random


@dataclass
class Receiver:
    protocol: str
    window: int
    delivered: list = field(default_factory=list)
    buffer: dict = field(default_factory=dict)

    def receive(self, number, payload):
        expected = len(self.delivered)
        if self.protocol == "gbn":
            if number == expected:
                self.delivered.append(payload)
            return len(self.delivered) - 1

        if number < expected:
            return number
        if number >= expected + self.window:
            return None
        self.buffer[number] = payload
        while len(self.delivered) in self.buffer:
            self.delivered.append(self.buffer.pop(len(self.delivered)))
        return number


class Channel:
    def __init__(self, loss, seed, schedule, forced_losses):
        self.loss = loss
        self.random = Random(seed)
        self.schedule = schedule
        self.forced_losses = forced_losses
        self.attempts = Counter()

    def send(self, number, payload):
        self.attempts[number] += 1
        attempt = (number, self.attempts[number])
        if attempt not in self.forced_losses and self.random.random() >= self.loss:
            self.schedule(1, "data", (number, payload))

    def acknowledge(self, number):
        if number is not None:
            self.schedule(1, "ack", number)


class Sender:
    def __init__(self, protocol, window, packets, timeout, channel, schedule):
        self.protocol = protocol
        self.window = window
        self.packets = packets
        self.timeout = timeout
        self.channel = channel
        self.schedule = schedule
        self.base = 0
        self.next_number = 0
        self.acknowledged = set()
        self.timers = {}
        self.timer_ids = count()

    def start_timer(self, number):
        token = next(self.timer_ids)
        self.timers[number] = token
        self.schedule(self.timeout, "timeout", (number, token))

    def refill(self):
        while self.next_number < min(len(self.packets), self.base + self.window):
            number = self.next_number
            self.channel.send(number, self.packets[number])
            if self.protocol == "sr":
                self.start_timer(number)
            self.next_number += 1
        if self.protocol == "gbn" and self.base < self.next_number and not self.timers:
            self.start_timer(self.base)

    def acknowledge(self, number):
        if not self.base <= number < self.next_number:
            return
        if self.protocol == "gbn":
            self.timers.clear()
            self.base = number + 1
        else:
            self.timers.pop(number, None)
            self.acknowledged.add(number)
            while self.base in self.acknowledged:
                self.acknowledged.remove(self.base)
                self.base += 1
        self.refill()

    def expire(self, number, token):
        if self.timers.get(number) != token:
            return
        if self.protocol == "gbn":
            for pending in range(self.base, self.next_number):
                self.channel.send(pending, self.packets[pending])
        else:
            self.channel.send(number, self.packets[number])
        self.start_timer(number)


@dataclass
class Result:
    attempts: dict
    ticks: int

    @property
    def overhead(self):
        return 100 * (sum(self.attempts.values()) - len(self.attempts)) / len(self.attempts)


def simulate(protocol, packets, window, loss, seed=0, *, timeout=5, forced_losses=()):
    """Packets carry arbitrary payloads. Loss is applied to data frames only."""
    packets = tuple(packets)
    if protocol not in {"gbn", "sr"} or not packets or window < 1:
        raise ValueError("Choose gbn or sr, a positive window and at least one packet.")
    if not 0 <= loss < 1 or timeout <= 2:
        raise ValueError("Loss must be in [0, 1) and timeout must exceed the RTT of 2 ticks.")
    now = 0
    events = []
    order = count()

    def schedule(delay, kind, payload):
        heappush(events, (now + delay, next(order), kind, payload))

    channel = Channel(loss, seed, schedule, frozenset(forced_losses))
    sender = Sender(protocol, window, packets, timeout, channel, schedule)
    receiver = Receiver(protocol, window)
    sender.refill()
    while sender.base < len(packets):
        now, _, kind, payload = heappop(events)
        if kind == "data":
            channel.acknowledge(receiver.receive(*payload))
        elif kind == "ack":
            sender.acknowledge(payload)
        else:
            sender.expire(*payload)
    if tuple(receiver.delivered) != packets:
        raise RuntimeError("Delivered payloads differ from the original message.")
    return Result(dict(channel.attempts), now)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protocol", choices=["gbn", "sr"], required=True)
    parser.add_argument("--loss", type=float, default=10, help="Data loss probability in percent")
    parser.add_argument("--window", type=int, default=4)
    parser.add_argument("--packets", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    try:
        result = simulate(args.protocol, range(args.packets), args.window, args.loss / 100, args.seed)
    except ValueError as error:
        parser.error(str(error))
    print(f"Packets delivered: {args.packets}")
    print(f"Transmission attempts: {sum(result.attempts.values())}")
    print(f"Overhead: {result.overhead:.2f}%")
    print(f"Elapsed ticks: {result.ticks}")


if __name__ == "__main__":
    main()
