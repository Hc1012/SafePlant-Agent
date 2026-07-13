"""Generate release figures from the frozen final-evaluation artifacts.

No model fitting, simulation, API calls, or result recomputation occurs here.
The script reads only results/final/offline_summary.json and
results/final/llm_results.json and writes PNGs under docs/figures/.
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
FINAL = ROOT / "results" / "final"
FIG = ROOT / "docs" / "figures"
FIG.mkdir(parents=True, exist_ok=True)


def load_results() -> dict[str, dict]:
    offline = json.loads((FINAL / "offline_summary.json").read_text())
    llm = json.loads((FINAL / "llm_results.json").read_text())["summary"]
    return {
        "Continue": offline["eval|B0_continue"],
        "Max cool": offline["eval|B1_max_cool"],
        "Rule table": offline["eval|B2_rule_table"],
        "LLM first": llm["eval|LLM_first"],
        "LLM retry": llm["eval|LLM_post_retry"],
    }


def annotate_bars(ax, bars, fmt: str) -> None:
    for bar in bars:
        value = bar.get_height()
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            value,
            format(value, fmt),
            ha="center",
            va="bottom",
            fontsize=9,
        )


def make_safety(results: dict[str, dict]) -> None:
    labels = list(results)
    values = [results[k]["safety_rate"] for k in labels]
    fig, ax = plt.subplots(figsize=(10, 6))
    bars = ax.bar(labels, values)
    ax.set_ylim(0.55, 0.72)
    ax.set_ylabel("Safety rate (higher is better)")
    ax.set_title("Final sealed evaluation: post-gate safety across 101 scenarios")
    ax.grid(axis="y", alpha=0.25)
    annotate_bars(ax, bars, ".4f")
    fig.tight_layout()
    fig.savefig(FIG / "headline_final_eval_safety.png", dpi=180)
    plt.close(fig)


def make_regret(results: dict[str, dict]) -> None:
    labels = list(results)
    values = [results[k]["mean_regret"] for k in labels]
    fig, ax = plt.subplots(figsize=(10, 6))
    bars = ax.bar(labels, values)
    ax.set_ylim(210, 260)
    ax.set_ylabel("Mean regret vs oracle (lower is better)")
    ax.set_title("Final sealed evaluation: action quality after the safety gate")
    ax.grid(axis="y", alpha=0.25)
    annotate_bars(ax, bars, ".2f")
    fig.tight_layout()
    fig.savefig(FIG / "final_eval_regret.png", dpi=180)
    plt.close(fig)


def make_gate_outcomes(results: dict[str, dict]) -> None:
    labels = list(results)
    categories = ["correct_approve", "gate_save", "over_block", "gate_miss"]
    pretty = ["Correct approve", "Gate save", "Over-block", "Gate miss"]
    bottom = np.zeros(len(labels), dtype=float)
    fig, ax = plt.subplots(figsize=(10, 6))
    for category, name in zip(categories, pretty):
        values = np.array([
            results[k]["gate_outcomes"].get(category, 0) for k in labels
        ], dtype=float)
        ax.bar(labels, values, bottom=bottom, label=name)
        bottom += values
    ax.set_ylabel("Scenarios")
    ax.set_title("Final sealed evaluation: gate decisions by proposer")
    ax.legend(loc="upper right")
    ax.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    fig.savefig(FIG / "final_eval_gate_outcomes.png", dpi=180)
    plt.close(fig)


def make_architecture() -> None:
    fig, ax = plt.subplots(figsize=(12, 4.5))
    ax.set_xlim(0, 12)
    ax.set_ylim(0, 4.5)
    ax.axis("off")

    boxes = [
        (0.4, 1.5, 2.0, 1.2, "Frozen detection\n+ RF diagnosis"),
        (3.0, 1.5, 2.0, 1.2, "Action proposer\nLLM or baseline"),
        (5.6, 1.5, 2.0, 1.2, "Counterfactual\nphysics rollouts"),
        (8.2, 1.5, 1.6, 1.2, "Safety gate\napprove / reject\n/ escalate"),
        (10.4, 1.5, 1.2, 1.2, "Simulated\nexecutor"),
    ]
    for x, y, w, h, label in boxes:
        rect = plt.Rectangle((x, y), w, h, fill=False, linewidth=1.8)
        ax.add_patch(rect)
        ax.text(x + w / 2, y + h / 2, label, ha="center", va="center", fontsize=10)

    for x1, x2 in [(2.4, 3.0), (5.0, 5.6), (7.6, 8.2), (9.8, 10.4)]:
        ax.annotate("", xy=(x2, 2.1), xytext=(x1, 2.1),
                    arrowprops={"arrowstyle": "->", "linewidth": 1.8})

    ax.text(6.0, 3.75, "AI proposes. Physics validates. Safety gate decides.",
            ha="center", va="center", fontsize=14, fontweight="bold")
    ax.text(6.0, 0.6,
            "The proposer never receives a plant or executor handle; every action is simulated and audited.",
            ha="center", va="center", fontsize=10)
    fig.tight_layout()
    fig.savefig(FIG / "final_architecture.png", dpi=180, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    results = load_results()
    make_safety(results)
    make_regret(results)
    make_gate_outcomes(results)
    make_architecture()
    for name in [
        "headline_final_eval_safety.png",
        "final_eval_regret.png",
        "final_eval_gate_outcomes.png",
        "final_architecture.png",
    ]:
        print(FIG / name)


if __name__ == "__main__":
    main()
