"""Visual evidence computed from the frozen poses and input triangles."""

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from sherd_fit.geometry import Mesh, inverse
from sherd_fit.record import manifest
from sherd_fit.render import font, render


BG = "#f5f3ed"
INK = "#223e37"
TEXT = "#453f37"


def _before(task):
    color, piece = task
    m = Mesh.read(piece.path)
    return render([(m, np.eye(4), color)], (139, 106), samples=1)[0]


def _row(task):
    n, group, pieces, entries, colors = task
    names = {i: pieces[i].name for i in sorted(group.poses)}
    keys = {entries[name].source for name in names.values()}
    anchor = max(names, key=lambda i: pieces[i].area)
    scene = [(Mesh.read(pieces[i].path), group.poses[i], colors[i]) for i in names]
    truth = []
    if len(keys) == 1:
        def answer(i):
            e = entries[names[i]]
            return np.loadtxt(e.reference) @ inverse(e.transform)
        align = group.poses[anchor] @ inverse(answer(anchor))
        truth = [(m, align @ answer(i), c) for i, (m, _, c) in zip(names, scene)]
    im = Image.new("RGB", (1500, 365), BG)
    caption = ImageDraw.Draw(im)
    title = f"{n:02}    {' + '.join(sorted(keys))}     /     {len(names)} pieces     /     {len(group.joins)} joins"
    caption.text((20, 6), title, font=font(19, True), fill=INK)
    cameras = [(scene, 24, 16), (truth, 24, 16), (scene, 194, 19), (scene, 20, 78)]
    for k, (parts, a, b) in enumerate(cameras):
        if not parts:
            caption.text((401, 170), "Mixed sources", fill="#95351c", font=font(18, True))
            continue
        view, _ = render(parts, (370, 306), a, b, samples=1)
        im.paste(view, (375*k+2, 36))
    caption.line((20, 356, 1480, 356), fill="#d8d4c9")
    return im


def evidence(result, entries, prefix, workers):
    prefix = Path(prefix)
    n = len(result.pieces)
    ids = {p.name: i for i, p in enumerate(result.pieces)}
    colors = {ids[p["file"]]: p["colour"] for p in manifest(result, "")["pieces"]}
    order = list(colors)
    w = 10 if n > 10 else n
    h = (n+w-1)//w
    im = Image.new("RGB", (max(w*150, 720), 108+135*h), BG)
    d = ImageDraw.Draw(im)
    d.text((18, 14), f"Incoming tray   /   {n} scans", font=font(28, True, True), fill=INK)
    d.text((19, 57), "Each input scan shown to fit. Colours repeat on large trays.",
           font=font(16), fill=TEXT)
    with ProcessPoolExecutor(workers) as pool:
        for k, view in enumerate(pool.map(_before, [(colors[i], result.pieces[i]) for i in order])):
            x, y = k % w * 150, 94 + k//w * 135
            im.paste(view, (x+5, y))
            d.text((x+75, y+110), f"{k+1:03}", font=font(14), fill=TEXT, anchor="mt")
        im.save(str(prefix)+"-before.png")
        if not result.groups:
            d.rectangle((0, 0, im.width, 90), fill=BG)
            d.text((18, 14), f"No joins retained    /    {n} loose", font=font(28, True, True), fill=INK)
            d.text((19, 57), "Every piece remains in the inventory without an assigned pose.",
                   font=font(16), fill=TEXT)
            im.save(str(prefix)+"-after-1.png")
            return
        tasks = [(i, g, result.pieces, entries, colors) for i, g in enumerate(result.groups, 1)]
        rows = list(pool.map(_row, tasks))
    for page in range(0, len(rows), 5):
        selected = rows[page:page+5]
        sheet = Image.new("RGB", (1500, 137+365*len(selected)), BG)
        d = ImageDraw.Draw(sheet)
        count = f"{len(rows)} assemblies" if len(rows) != 1 else "1 assembly"
        d.text((18, 12), f"{n} scans    /    {count}    /    {len(result.loose)} loose",
               font=font(29, True, True), fill=INK)
        d.text((20, 56), "Reference uses the same pieces and the same largest sherd as anchor. Each view is scaled to fit.",
               font=font(17), fill=TEXT)
        for k, title in enumerate(["Proposed fit", "Reference", "Reverse", "From above"]):
            d.text((20+375*k, 98), title, font=font(20, True), fill=TEXT)
        for k, row in enumerate(selected):
            sheet.paste(row, (0, 135+365*k))
        sheet.save(f"{prefix}-after-{page//5+1}.png")
