"""Run the experiment and regenerate the CSV and figure."""
import csv
from pathlib import Path
from statistics import mean

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from simulator import simulate


PROTOCOLS = {"gbn": "Go-Back-N", "sr": "Selective Repeat"}
WINDOWS = (1, 2, 4, 8, 16)
LOSSES = (0, 2, 5, 10, 15, 20, 30)
PACKETS = range(1000)
RUNS = 30


def check():
    for protocol, expected in [("gbn", 7), ("sr", 5)]:
        result = simulate(protocol, ["a", "b", "c", "d"], 4, 0, forced_losses={(1, 1)})
        assert sum(result.attempts.values()) == expected
        for window in WINDOWS:
            assert simulate(protocol, PACKETS, window, 0).overhead == 0
    for seed in range(RUNS):
        args = (PACKETS, 1, 0.3, seed)
        assert simulate("gbn", *args) == simulate("sr", *args)


def main():
    check()
    output = Path(__file__).resolve().parent
    figure, panels = plt.subplots(1, 2, sharey=True, figsize=(11, 4.7), layout="constrained")
    with (output / "results.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["protocol", "window", "loss_percent", "runs", "mean_overhead_percent"])
        for (protocol, title), panel in zip(PROTOCOLS.items(), panels):
            for window in WINDOWS:
                values = []
                for loss in LOSSES:
                    average = mean(
                        simulate(protocol, PACKETS, window, loss / 100, seed).overhead
                        for seed in range(RUNS)
                    )
                    values.append(average)
                    writer.writerow([protocol, window, loss, RUNS, f"{average:.6f}"])
                panel.plot(LOSSES, values, marker="o", label=f"WIN = {window}")
            panel.set(title=title, xlabel="Вероятность потери пакета, %", xticks=LOSSES)
            panel.grid(alpha=0.25)
        panels[0].set_ylabel("Дополнительные отправки, %")
        panels[0].legend()
        panels[1].set_ylim(bottom=0)
    figure.savefig(output / "overhead.png", dpi=180)


if __name__ == "__main__":
    main()
