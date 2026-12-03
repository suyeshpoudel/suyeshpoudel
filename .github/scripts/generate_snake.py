"""Generate profile animations from the repository owner's contribution calendar."""

import json
import os
from pathlib import Path
from urllib.request import Request, urlopen

from PIL import Image, ImageColor, ImageDraw


ROWS = 7
CELL = 16
DOT = 12
SNAKE_WIDTH = 11
STEP_MS = 70
HOLD_MS = 700
START = [(0, -2), (-1, -2), (-1, -1), (0, -1)]
LIGHT = ("#ebedf0", "#9be9a8", "#40c463", "#30a14e", "#216e39")
DARK = ("#161b22", "#01311f", "#034525", "#0f6d31", "#00c647")
OCEAN = ("#bfd6f6", "#8dbdff", "#64a1f4", "#4b91f1", "#3c7dd9")
LEVELS = {
    "NONE": 0,
    "FIRST_QUARTILE": 1,
    "SECOND_QUARTILE": 2,
    "THIRD_QUARTILE": 3,
    "FOURTH_QUARTILE": 4,
}


def fetch_calendar(username, token):
    query = """
        query ($login: String!) {
          user(login: $login) {
            contributionsCollection {
              contributionCalendar {
                weeks { contributionDays { weekday contributionLevel } }
              }
            }
          }
        }
    """
    request = Request(
        os.environ.get("GITHUB_GRAPHQL_URL", "https://api.github.com/graphql"),
        data=json.dumps({"query": query, "variables": {"login": username}}).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with urlopen(request, timeout=30) as response:
        result = json.load(response)
    if result.get("errors"):
        raise RuntimeError(result["errors"][0]["message"])
    user = result["data"]["user"]
    if user is None:
        raise RuntimeError(f"GitHub user {username!r} was not found")
    weeks = user["contributionsCollection"]["contributionCalendar"]["weeks"]
    cells = {
        (x, day["weekday"]): LEVELS[day["contributionLevel"]]
        for x, week in enumerate(weeks)
        for day in week["contributionDays"]
    }
    return len(weeks), cells


def play(weeks, cells):
    # Sweeping adjacent columns visits each square once, so a growing tail
    # cannot collide with the head, even when every day has contributions.
    route = START.copy()
    for x in range(weeks):
        rows = range(ROWS) if x % 2 == 0 else range(ROWS - 1, -1, -1)
        route.extend((x, y) for y in rows)

    tails = [0]
    eaten = {}
    for step, point in enumerate(route[len(START):], start=1):
        tail = tails[-1]
        if cells.get(point, 0):
            eaten[point] = step
        else:
            tail += 1
        tails.append(tail)
    return route, tails, eaten


def center(point):
    x, y = point
    return x * CELL + CELL // 2, y * CELL + CELL // 2


def render_svg(weeks, cells, route, tails, eaten, colors):
    width = (weeks + 2) * CELL
    height = (ROWS + 5) * CELL
    duration = (len(tails) - 1) * STEP_MS + HOLD_MS
    path = "M" + "L".join(f"{x},{y}" for x, y in map(center, route))
    gap = len(route) * CELL

    def percent(step):
        return f"{step * STEP_MS / duration:.5%}"

    keyframes = []
    for step, tail in enumerate(tails):
        length = (step + len(START) - 1 - tail) * CELL
        selector = percent(step)
        if step == len(tails) - 1:
            selector += ",100%"
        keyframes.append(
            f"{selector}{{stroke-dasharray:{length}px {gap}px;"
            f"stroke-dashoffset:{-tail * CELL}px}}"
        )
    styles = [f"@keyframes move{{{''.join(keyframes)}}}"]
    dots = []
    for (x, y), level in cells.items():
        animation = ""
        if level:
            step = eaten[(x, y)]
            styles.append(f"@keyframes eat{step}{{{percent(step)},100%{{fill:{colors[0]}}}}}")
            animation = f' style="animation:eat{step} {duration}ms step-end infinite"'
        dots.append(
            f'<rect x="{x * CELL + 2}" y="{y * CELL + 2}" width="{DOT}" height="{DOT}"'
            f' rx="2" fill="{colors[level]}"{animation}/>'
        )

    bar = []
    for index, (point, step) in enumerate(eaten.items()):
        left = round(index * weeks * CELL / len(eaten))
        right = round((index + 1) * weeks * CELL / len(eaten))
        styles.append(f"@keyframes add{step}{{{percent(step)},100%{{opacity:1}}}}")
        bar.append(
            f'<rect x="{left}" y="{(ROWS + 2) * CELL}" width="{right - left}" height="{DOT}"'
            f' fill="{colors[cells[point]]}" opacity="0"'
            f' style="animation:add{step} {duration}ms step-end infinite"/>'
        )

    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{-CELL} {-2 * CELL} {width} {height}"'
        f' width="{width}" height="{height}">',
        '<title>Snake growing as it eats GitHub contributions</title>',
        f"<style>{''.join(styles)}</style>",
        *dots,
        *bar,
        f'<path d="{path}" fill="none" stroke="purple" stroke-width="{SNAKE_WIDTH}"',
        f' stroke-linecap="round" stroke-linejoin="round" stroke-dasharray="{(len(START) - 1) * CELL} {gap}"',
        f' style="animation:move {duration}ms linear infinite"/>',
        "</svg>",
    ])


def render_gif(output, weeks, cells, route, tails, eaten):
    size = ((weeks + 2) * CELL, (ROWS + 5) * CELL + 14)
    base = Image.new("P", size)
    palette = [channel for color in ("#ffffff", *OCEAN, "orange") for channel in ImageColor.getrgb(color)]
    base.putpalette(palette)
    grid = ImageDraw.Draw(base)
    for (x, y), level in cells.items():
        left, top = (x + 1) * CELL + 2, (y + 2) * CELL + 2
        grid.rounded_rectangle((left, top, left + DOT - 1, top + DOT - 1), radius=2, fill=level + 1)

    points = [(x + CELL, y + 2 * CELL) for x, y in map(center, route)]
    frames = []
    bar_top = (ROWS + 4) * CELL
    bar_count = 0
    radius = SNAKE_WIDTH // 2
    for step, tail in enumerate(tails):
        head = step + len(START) - 1
        x, y = route[head]
        if step and (x, y) in eaten:
            left, top = (x + 1) * CELL + 2, (y + 2) * CELL + 2
            grid.rounded_rectangle((left, top, left + DOT - 1, top + DOT - 1), radius=2, fill=1)
            bar_left = CELL + round(bar_count * weeks * CELL / len(eaten))
            bar_count += 1
            bar_right = CELL + round(bar_count * weeks * CELL / len(eaten)) - 1
            grid.rectangle((bar_left, bar_top, bar_right, bar_top + DOT - 1), fill=cells[(x, y)] + 1)

        frame = base.copy()
        draw = ImageDraw.Draw(frame)
        body = points[tail:head + 1]
        draw.line(body, fill=6, width=SNAKE_WIDTH)
        for x, y in body:
            draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=6)
        frames.append(frame)

    frames[0].save(
        output, save_all=True, append_images=frames[1:],
        duration=[STEP_MS] * (len(frames) - 1) + [HOLD_MS],
        loop=0, transparency=0, disposal=2,
    )


def main():
    weeks, cells = fetch_calendar(os.environ["GITHUB_REPOSITORY_OWNER"], os.environ["GITHUB_TOKEN"])
    route, tails, eaten = play(weeks, cells)
    output = Path("dist")
    output.mkdir(exist_ok=True)
    for filename, colors in [("github-snake.svg", LIGHT), ("github-snake-dark.svg", DARK)]:
        (output / filename).write_text(render_svg(weeks, cells, route, tails, eaten, colors), encoding="utf-8")
    render_gif(output / "ocean.gif", weeks, cells, route, tails, eaten)


if __name__ == "__main__":
    main()
