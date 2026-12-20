"""The README table of near-miss shares, and the marker splice that keeps it current."""

from __future__ import annotations

from nearmiss.select import _number, classify, is_near

BEGIN = "<!-- nearmiss:begin -->"
END = "<!-- nearmiss:end -->"
HEADER = "| benchmark | rejected with a score | within 1% | share | improved but fell short |"


def entry(name, rows, tolerance=0.01) -> dict:
    scored = 0
    near = 0
    short = 0
    for row in rows:
        if row.get("outcome") != "rejected":
            continue
        score = row.get("score")
        frontier = row.get("frontier_score")
        if not _number(score) or not _number(frontier) or frontier == 0:
            continue
        scored += 1
        if is_near(score, frontier, tolerance):
            near += 1
            if classify(row.get("reason")) == "improved_but_short":
                short += 1
    share = (200 * near + scored) // (2 * scored) if scored else 0
    return {
        "name": name,
        "rejected_scored": scored,
        "near": near,
        "share": share,
        "improved_but_short": short,
    }


def render(entries) -> str:
    lines = [HEADER, "| --- | ---: | ---: | ---: | ---: |"]
    for item in sorted(entries, key=lambda e: (-e["near"], e["name"])):
        lines.append(
            f"| {item['name']} | {item['rejected_scored']:,} | {item['near']:,} "
            f"| {item['share']}% | {item['improved_but_short']:,} |"
        )
    return "\n".join(lines) + "\n"


def block(entries) -> str:
    return render(entries)


def splice(readme: str, block: str) -> str:
    if readme.count(BEGIN) != 1 or readme.count(END) != 1:
        raise ValueError("the README needs exactly one begin marker and one end marker")
    start = readme.index(BEGIN)
    stop = readme.index(END)
    if stop < start:
        raise ValueError("the end marker comes before the begin marker")
    return readme[:start] + BEGIN + "\n" + block + readme[stop:]


def current(readme: str, block: str) -> bool:
    return splice(readme, block) == readme
