# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["cadquery"]
# ///
"""4WD シャーシ（タミヤ ダブルギヤボックス 70168 x 2）の STL を params.toml から作る.

    uv run build.py                    # params.toml を読んで stl/ に書き出す
    uv run build.py --params my.toml   # 別のパラメータファイルを使う

Fusion は要らない。出力:
  stl/Chassis4wd.stl  底板 + 左右の壁（ギヤボックスをボルト留めする。上下逆さまに置かず、底板を下にして印刷）
  stl/Deck4wd.stl     電子部品を載せる上段（壁の上にネジ留め。そのまま平らに印刷）
  標準出力に、軸間距離・地上高・タイヤの届き・ベッドに入るか・部品が載るかの確認を出す

座標系: X = 前, Y = 左, Z = 上, 原点 = 底板の下面の中心。単位は mm。
ギヤボックスは、ギヤ側の端を外（前・後ろ）に向け、モーターを中央に向けて置く。
"""

import argparse
import sys
import tomllib
from pathlib import Path

import cadquery as cq

HERE = Path(__file__).resolve().parent


def load(path):
    with open(path, "rb") as f:
        return tomllib.load(f)


def derive(c):
    g, ch = c["gearbox"], c["chassis"]
    d = {}
    d["gb_z0"] = ch["plate_t"] + ch["lift"]                      # ギヤボックスの底面の高さ
    d["gb_z1"] = d["gb_z0"] + g["thickness"]                     # ギヤボックスの上面
    d["half_gap"] = ch["gearbox_gap"] / 2
    d["span"] = 2 * g["length"] + ch["gearbox_gap"]              # 2 箱の X 方向の長さ
    d["plate_l"] = d["span"] + 2 * ch["end_margin"]
    d["inner_w"] = g["width"] + 2 * ch["side_clear"]             # 壁と壁の内側のすき間
    d["plate_w"] = d["inner_w"] + 2 * ch["wall_t"]
    d["wall_top"] = d["gb_z1"] + ch["deck_gap"]
    d["axle_z"] = d["gb_z0"] + g["shaft_height"]
    d["axle_x"] = d["half_gap"] + g["length"] - g["shaft_from_gear_end"]  # 前の車軸（後ろは -）
    return d


def gearbox_features(c, d):
    """(x, z, 径) の穴と車軸の位置を、前後 2 箱ぶん返す."""
    g = c["gearbox"]
    zc = d["gb_z0"] + g["thickness"] / 2
    holes, axles = [], []
    for sign in (+1, -1):  # +1 = 前の箱（ギヤ側の端が前）, -1 = 後ろの箱
        gear_end = sign * (d["half_gap"] + g["length"])
        for dist, sp in ((g["hole_ab_from_gear_end"], g["hole_ab_spacing"]),
                         (g["hole_cd_from_gear_end"], g["hole_cd_spacing"])):
            x = gear_end - sign * dist
            for dz in (+sp / 2, -sp / 2):
                holes.append((x, zc + dz))
        axles.append((gear_end - sign * g["shaft_from_gear_end"], d["axle_z"]))
    return holes, axles


def xz_cylinders(points, dia, length):
    """Y 方向に貫通する円柱（切り取り用）。points は (x, z)."""
    wp = cq.Workplane("XZ")
    return wp.pushPoints(points).circle(dia / 2).extrude(length / 2, both=True)


def screw_xs(c, d):
    """上段をとめる M2 の位置（壁の上面）。M3 の取付穴の列と重ならないよう、穴の列の中間に置く."""
    g, ch = c["gearbox"], c["chassis"]
    gear_end = d["half_gap"] + g["length"]
    ab = gear_end - g["hole_ab_from_gear_end"]
    cd = gear_end - g["hole_cd_from_gear_end"]
    mid = (ab + cd) / 2
    return [-mid, 0.0, mid]


def build_chassis(c, d):
    ch = c["chassis"]
    wall_l = d["span"] + 2 * ch["wall_margin"]
    plate = (cq.Workplane("XY").box(d["plate_l"], d["plate_w"], ch["plate_t"], centered=(True, True, False))
             .edges("|Z").fillet(ch["corner_r"]))
    wall_h = d["wall_top"] - ch["plate_t"]
    shape = plate
    y_wall = d["inner_w"] / 2 + ch["wall_t"] / 2
    for s in (+1, -1):
        wall = (cq.Workplane("XY").box(wall_l, ch["wall_t"], wall_h, centered=(True, True, False))
                .translate((0, s * y_wall, ch["plate_t"])))
        shape = shape.union(wall)
    holes, axles = gearbox_features(c, d)
    big = d["plate_w"] + 4
    # 取付ボルト（M3）と出力軸の穴は、左右の壁だけを貫通する（壁の間は空間）
    shape = shape.cut(xz_cylinders(holes, ch["m3_hole_d"], big))
    shape = shape.cut(xz_cylinders(axles, ch["shaft_hole_d"], big))
    # 上段をとめる M2 の下穴（壁の上面から）
    pts = [(x, s * y_wall) for x in screw_xs(c, d) for s in (+1, -1)]
    pilot = (cq.Workplane("XY").workplane(offset=d["wall_top"]).pushPoints(pts)
             .circle(ch["m2_pilot_d"] / 2).extrude(-ch["m2_pilot_depth"]))
    shape = shape.cut(pilot)
    return shape


def build_deck(c, d):
    ch = c["chassis"]
    deck = (cq.Workplane("XY").box(d["plate_l"], d["plate_w"], ch["deck_t"], centered=(True, True, False))
            .edges("|Z").fillet(ch["corner_r"]))
    y_wall = d["inner_w"] / 2 + ch["wall_t"] / 2
    pts = [(x, s * y_wall) for x in screw_xs(c, d) for s in (+1, -1)]
    return deck.cut(cq.Workplane("XY").pushPoints(pts).circle(ch["m2_clear_d"] / 2).extrude(ch["deck_t"]))


def bbox(shape):
    b = shape.val().BoundingBox()
    return b.xlen, b.ylen, b.zlen


def report(c, d, chassis, deck):
    g, ch, t, parts = c["gearbox"], c["chassis"], c["tire"], c["parts"]
    notes, warns = [], []
    wheelbase = 2 * d["axle_x"]
    notes.append(f"軸間距離: {wheelbase:.1f} mm / 前後のタイヤのすき間: {wheelbase - t['diameter']:.1f} mm")
    if wheelbase < t["diameter"]:
        warns.append("前後のタイヤがぶつかる。gearbox_gap を増やす")
    ground = d["axle_z"] - t["diameter"] / 2
    notes.append(f"地面から底板の下面まで: {-ground:.1f} mm（タイヤが底板より {t['diameter'] / 2 - d['axle_z']:.1f} mm 下に出る）"
                 if ground < 0 else f"タイヤの底が底板の下面より {ground:.1f} mm 上（地面に届かない。タイヤか軸の高さを見直す）")
    if ground > 0:
        warns.append("タイヤが底板より下に出ない")
    need = ch["side_clear"] + ch["wall_t"] + t["wall_gap"] + t["width"]
    notes.append(f"シャフトがタイヤの外側の面まで届くのに必要な出幅: {need:.1f} mm（gearbox.shaft_out = {g['shaft_out']:.1f} mm）")
    if g["shaft_out"] < need:
        warns.append(f"シャフトの出幅が足りない（{g['shaft_out']:.1f} < {need:.1f}）。実測の #10 を確かめる")
    for name, (l, w, h), bed in (("Chassis4wd", bbox(chassis), c["print"]["bed"]),
                                 ("Deck4wd", bbox(deck), c["print"]["bed"])):
        notes.append(f"{name}: {l:.1f} x {w:.1f} x {h:.1f} mm")
        if l > bed[0] or w > bed[1] or h > bed[2]:
            warns.append(f"{name} がベッド {bed} に入らない（前後 2 枚に分ける）")
    # ブレッドボードを X 方向に置き、電池ボックスをその前か後ろに（縦横どちらかで）並べる
    bx, by = parts["breadboard"]
    tx, ty = parts["battery"]
    if bx > d["plate_l"] or by > d["plate_w"]:
        warns.append(f"ブレッドボード {bx:.0f} x {by:.0f} が上段 {d['plate_l']:.0f} x {d['plate_w']:.0f} に載らない")
    elif not any(bx + a <= d["plate_l"] and b <= d["plate_w"] for a, b in ((tx, ty), (ty, tx))):
        warns.append(f"ブレッドボードと電池ボックスが上段 {d['plate_l']:.0f} x {d['plate_w']:.0f} に並ばない（電池を壁の外や下に出す）")
    # 上段の M2 下穴が M3 の取付穴・出力軸の穴と近すぎないか
    holes, axles = gearbox_features(c, d)
    y_wall = d["inner_w"] / 2 + ch["wall_t"] / 2
    pilot_z = d["wall_top"] - ch["m2_pilot_depth"] / 2
    for sx in screw_xs(c, d):
        for hx, hz in holes + axles:
            r = (ch["shaft_hole_d"] if (hx, hz) in axles else ch["m3_hole_d"]) / 2
            if ((sx - hx) ** 2 + (pilot_z - hz) ** 2) ** 0.5 < r + ch["m2_pilot_d"] / 2 + 1.0:
                warns.append(f"上段の M2 下穴 x={sx:.1f} が穴 ({hx:.1f}, {hz:.1f}) に近すぎる")
    rim = ch["wall_t"] / 2 - ch["m2_clear_d"] / 2
    if rim < 1.2:
        warns.append(f"上段の M2 穴から縁まで {rim:.1f} mm しかない（wall_t を増やす）")
    if g["hole_d"] + 0.2 > ch["m3_hole_d"]:
        warns.append(f"取付穴の径 {g['hole_d']} mm に対して m3_hole_d {ch['m3_hole_d']} mm の余裕が足りない")
    for hx, hz in holes:
        if hz - ch["m3_hole_d"] / 2 < ch["plate_t"] or hz + ch["m3_hole_d"] / 2 > d["wall_top"]:
            warns.append(f"取付穴 ({hx:.1f}, {hz:.1f}) が底板か壁の上端にかかる")
    print("== 4WD シャーシ ==")
    for n in notes:
        print("  " + n)
    for w in warns:
        print("  [注意] " + w)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--params", default=str(HERE / "params.toml"))
    ap.add_argument("--out", default=str(HERE / "stl"))
    args = ap.parse_args(argv)

    c = load(args.params)
    d = derive(c)
    chassis, deck = build_chassis(c, d), build_deck(c, d)
    for name, s in (("Chassis4wd", chassis), ("Deck4wd", deck)):
        if not s.val().isValid():
            sys.exit(f"{name} の形が不正です。パラメータを見直してください")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, s in (("Chassis4wd", chassis), ("Deck4wd", deck)):
        cq.exporters.export(s, str(out / f"{name}.stl"), tolerance=0.05, angularTolerance=0.1)
        print(f"wrote {out / (name + '.stl')}")
    report(c, d, chassis, deck)


if __name__ == "__main__":
    main()
