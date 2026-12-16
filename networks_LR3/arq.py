"""Конечные узлы из ЛР1. Среда предоставляет методы send и acknowledge."""
from dataclasses import dataclass, field
from itertools import count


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
