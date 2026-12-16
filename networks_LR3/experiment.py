"""Пять экспериментов. Запуск из терминала: python experiment.py"""
import csv
from dataclasses import asdict
from pathlib import Path
from statistics import mean

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from simulator import Simulation

OUTPUT = Path(__file__).resolve().parent / "results"
RUNS = 30
BASE = dict(topology="line", routers=5, source=1, destination=5, packets=80,
            window=4, loss=5, timeout=16, failure=0, recovery=40, limit=50000)


def cases():
    for topology, source in [("line", 1), ("ring", 1), ("star", 2)]:
        yield "topology", topology, dict(topology=topology, source=source)
    for loss in [0, 2, 5, 10, 15]:
        yield "loss", loss, dict(loss=loss)
    for hops in range(1, 7):
        yield "length", hops, dict(routers=7, destination=1 + hops)
    for failure in [0, 5, 10, 15, 20]:
        yield "failures", failure, dict(topology="ring", destination=3, failure=failure)
    for timeout in [4, 6, 8, 10, 16, 24, 32]:
        yield "timeout", timeout, dict(timeout=timeout)


def save_csv(name, rows):
    with (OUTPUT / name).open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def plot(rows, case, label):
    figure, axes = plt.subplots(1, 2, figsize=(9.4, 3.35), layout="constrained")
    for ax, field, title in zip(axes, ["overhead_pct", "ticks"],
                                ["Накладные расходы, %", "Время передачи, такты"]):
        for protocol, color, marker in [("gbn", "#154d80", "o"), ("sr", "#b44a16", "s")]:
            values = [r for r in rows if r["case"] == case and r["protocol"] == protocol]
            x = [r["value"] for r in values]
            ax.plot(x, [r[field] for r in values], color=color, marker=marker,
                    lw=2, ms=5, label=protocol.upper())
        ax.set(xticks=x, xlabel=label, title=title)
        ax.set_ylim(bottom=0)
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(axis="y", alpha=.25)
        ax.legend(frameon=False)
    figure.savefig(OUTPUT / f"{case}.png", dpi=200)
    plt.close(figure)


def main():
    OUTPUT.mkdir(exist_ok=True)
    raw, summary = [], []
    for case, value, changes in cases():
        settings = BASE | changes
        for protocol in ("gbn", "sr"):
            key = dict(case=case, value=value, protocol=protocol)
            results = []
            for seed in range(RUNS):
                result = Simulation(protocol, seed=seed, **settings).run()
                if not result.complete:
                    raise RuntimeError(f"Превышено время в {key}, seed={seed}")
                raw.append(dict(**key, **settings, seed=seed, **asdict(result)))
                results.append(result)
            repeats = mean(r.repeats for r in results)
            summary.append(dict(**key, runs=RUNS, repeats=round(repeats, 6),
                                overhead_pct=round(100 * repeats / settings["packets"], 6),
                                ticks=round(mean(r.ticks for r in results), 6)))
        print(case, value, flush=True)
    save_csv("runs.csv", raw)
    save_csv("summary.csv", summary)
    for case, label in [("loss", "Потери на переходе, %"), ("length", "Число переходов"),
                        ("failures", "Вероятность разрыва за раунд, %"),
                        ("timeout", "Тайм-аут, такты")]:
        plot(summary, case, label)
    print(f"Выполнено прогонов: {len(raw)}. Результаты: {OUTPUT}")


if __name__ == "__main__":
    main()
