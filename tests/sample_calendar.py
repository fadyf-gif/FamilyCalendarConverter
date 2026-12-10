"""Draw a made-up schedule grid (no real people) for tests and build checks."""
from __future__ import annotations

import sys

from PIL import Image, ImageDraw, ImageFont

DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday",
        "Thursday", "Friday", "Saturday"]
SHIFTS = ["Jordan 0800-1600", "Morgan 1600-0000"]


def draw_sample(width: int = 1470) -> Image.Image:
    image = Image.new("RGB", (width, 620), "white")
    pen = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=19)
    left, column = 200, 170

    # Two weeks: Sunday June 28 to Saturday July 11, 2026.
    labels = [["28", "29", "30", "July 1", "2", "3", "4"],
              ["5", "6", "7", "8", "9", "10", "11"]]

    for week, row in enumerate(labels):
        top = 40 + week * 270
        pen.rectangle([left, top, left + 7 * column, top + 30], fill="cyan")
        pen.rectangle([left, top + 31, left + 7 * column, top + 260],
                      fill=(250, 205, 205))

        for index, name in enumerate(DAYS):
            x = left + index * column
            pen.text((x + 40, top + 4), name, font=font, fill="black")
            pen.text((x + column - 8, top + 38), row[index], font=font,
                     fill="black", anchor="ra")

            for line, shift in enumerate(SHIFTS):
                pen.text((x + 6, top + 80 + line * 60), shift, font=font,
                         fill="black")

    # A day note under the shifts, as on a real schedule (first Wednesday).
    pen.text((left + 3 * column + 6, 240), "Canada Day", font=font, fill="black")

    for index in range(8):
        x = left + index * column
        pen.line([x, 40, x, 570], fill="black", width=2)

    return image


if __name__ == "__main__":
    draw_sample().save(sys.argv[1])
