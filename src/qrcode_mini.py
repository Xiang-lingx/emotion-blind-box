# -*- coding: utf-8 -*-
"""
情绪盲盒 · 极简 QR 编码器（纯标准库）
=====================================

为什么自己写？
实体卡牌背面要印二维码，扫码直达 app 的对应情绪卡。引入 qrcode 库会破坏
「零第三方依赖」的承诺；二维码本身是完全可推导的数学结构，用 200 行标准库
实现即可，且便于在答辩时讲清楚原理。

实现范围（足够覆盖本项目 URL）：
  · 字节模式（Byte），支持 UTF-8（自动加 ECI 26 标识）
  · 纠错等级 L / M / Q / H
  · 版本 1-10（自动选择最小可用版本）
  · 8 种掩码 + 标准罚分选优
  · 输出 SVG（矢量、可印刷）与终端字符画（便于自测）

参考：ISO/IEC 18004:2015
"""

from __future__ import annotations

from typing import List, Optional, Tuple


# ---------------------------------------------------------------------------
# 容量表：[版本][纠错等级] = (总数据码字数, 每块纠错码字, 块数)
# 只列到版本 10，足够容纳 ~200 字节的 URL
# ---------------------------------------------------------------------------
CAPACITY = {
    # version: {ec: (total_data_codewords, ec_per_block, num_blocks)}
    1:  {"L": (19, 7, 1), "M": (16, 10, 1), "Q": (13, 13, 1), "H": (9, 17, 1)},
    2:  {"L": (34, 10, 1), "M": (28, 16, 1), "Q": (22, 22, 1), "H": (16, 28, 1)},
    3:  {"L": (55, 15, 1), "M": (44, 26, 1), "Q": (34, 18, 2), "H": (26, 22, 2)},
    4:  {"L": (80, 20, 1), "M": (64, 18, 2), "Q": (48, 26, 2), "H": (36, 16, 4)},
    5:  {"L": (108, 26, 1), "M": (86, 24, 2), "Q": (62, 18, 4), "H": (46, 22, 4)},
    6:  {"L": (136, 18, 2), "M": (108, 16, 4), "Q": (76, 24, 4), "H": (60, 28, 4)},
    7:  {"L": (156, 20, 2), "M": (124, 18, 4), "Q": (88, 18, 6), "H": (66, 26, 5)},
    8:  {"L": (194, 24, 2), "M": (154, 22, 4), "Q": (110, 22, 6), "H": (86, 26, 6)},
    9:  {"L": (232, 30, 2), "M": (182, 22, 5), "Q": (132, 20, 8), "H": (100, 24, 8)},
    10: {"L": (274, 18, 4), "M": (216, 26, 5), "Q": (154, 24, 8), "H": (122, 28, 8)},
}

# 每个版本的总码字数（ISO/IEC 18004 表 1）
TOTAL_CODEWORDS = {
    1: 26, 2: 44, 3: 70, 4: 100, 5: 134,
    6: 172, 7: 196, 8: 242, 9: 292, 10: 346,
}

# 对齐图形中心坐标
ALIGN = {
    1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34],
    7: [6, 22, 38], 8: [6, 24, 42], 9: [6, 26, 46], 10: [6, 28, 50],
}

# 格式信息（纠错等级 + 掩码）的 BCH 生成
EC_BITS = {"L": 1, "M": 0, "Q": 3, "H": 2}
EC_FROM_BITS = {v: k for k, v in EC_BITS.items()}


def _gf_tables():
    exp = [0] * 512
    log = [0] * 256
    x = 1
    for i in range(255):
        exp[i] = x
        log[x] = i
        x <<= 1
        if x & 0x100:
            x ^= 0x11D
    for i in range(255, 512):
        exp[i] = exp[i - 255]
    return exp, log


GF_EXP, GF_LOG = _gf_tables()


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return GF_EXP[GF_LOG[a] + GF_LOG[b]]


def _rs_generator(degree: int) -> List[int]:
    poly = [1]
    for i in range(degree):
        new = [0] * (len(poly) + 1)
        for j, coef in enumerate(poly):
            new[j] ^= _gf_mul(coef, GF_EXP[i])
            new[j + 1] ^= coef
        poly = new
    # 系数按从高次到低次；去掉首项 1
    return poly[1:]


def _rs_encode(data: List[int], degree: int) -> List[int]:
    gen = _rs_generator(degree)
    res = [0] * degree
    for b in data:
        factor = b ^ res[0]
        res = res[1:] + [0]
        if factor:
            for i in range(degree):
                res[i] ^= _gf_mul(gen[i], factor)
    return res


def _bch_format(data: int) -> int:
    """格式信息 BCH(15,5)，生成多项式 0b10100110111。"""
    v = data << 10
    g = 0b10100110111
    for i in range(14, 9, -1):
        if v & (1 << i):
            v ^= g << (i - 10)
    return ((data << 10) | v) ^ 0b101010000010010


# ---------------------------------------------------------------------------
def _choose_version(nbytes: int, ec: str) -> int:
    # 模式指示 4bit + 长度 8bit(版本1-9) 或 16bit(版本10+) + 数据 + ECI 12bit
    for v in sorted(CAPACITY):
        data_cw = CAPACITY[v][ec][0]
        bits = 4 + (8 if v < 10 else 16) + 8 * nbytes + 12
        if bits <= data_cw * 8:
            return v
    raise ValueError("内容过长，超出本实现支持的版本范围（≤10）")


def _data_bits(text: str, version: int, ec: str) -> List[int]:
    raw = text.encode("utf-8")
    bits: List[int] = []

    def put(val: int, n: int):
        for i in range(n - 1, -1, -1):
            bits.append((val >> i) & 1)

    # 仅当包含非 ASCII 时才加 ECI（避免老扫码器不兼容，也省 12 bit）
    if any(b > 127 for b in raw):
        put(0b0111, 4)   # ECI
        put(26, 8)       # UTF-8
    put(0b0100, 4)       # Byte mode
    put(len(raw), 8 if version < 10 else 16)
    for b in raw:
        put(b, 8)

    data_cw = CAPACITY[version][ec][0]
    cap = data_cw * 8
    # 终止符
    bits.extend([0] * min(4, cap - len(bits)))
    while len(bits) % 8:
        bits.append(0)
    # 填充码字
    pad = [0xEC, 0x11]
    i = 0
    while len(bits) < cap:
        put(pad[i % 2], 8)
        i += 1
    return bits[:cap]


def _codewords(bits: List[int], version: int, ec: str) -> List[int]:
    n_data, ec_per_block, n_blocks = CAPACITY[version][ec]
    data = [int("".join(str(b) for b in bits[i:i + 8]), 2) for i in range(0, n_data * 8, 8)]

    # 分块：按标准，长块在前，各块长度差 1
    base, rem = divmod(n_data, n_blocks)
    sizes = [base + 1] * rem + [base] * (n_blocks - rem)
    blocks, pos = [], 0
    for size in sizes:
        blocks.append(data[pos:pos + size])
        pos += size

    ec_blocks = [_rs_encode(b, ec_per_block) for b in blocks]
    # 交织
    out: List[int] = []
    for i in range(max(len(b) for b in blocks)):
        for b in blocks:
            if i < len(b):
                out.append(b[i])
    for i in range(ec_per_block):
        for e in ec_blocks:
            out.append(e[i])
    return out


def _bitstream(codewords: List[int], version: int) -> List[int]:
    bits: List[int] = []
    for cw in codewords:
        for i in range(7, -1, -1):
            bits.append((cw >> i) & 1)
    n_modules = _size(version)
    total = n_modules * n_modules
    # 扣除功能图形占用的模块数（精确计算见 _build_matrix 的函数模块标记）
    return bits


def _size(version: int) -> int:
    return 21 + 4 * (version - 1)


def _set_module(m: List[List[Optional[bool]]], reserved: List[List[bool]], x: int, y: int, val: bool):
    if 0 <= x < len(m) and 0 <= y < len(m):
        m[y][x] = val
        reserved[y][x] = True


def _build_base(version: int) -> Tuple[List[List[Optional[bool]]], List[List[bool]]]:
    n = _size(version)
    m: List[List[Optional[bool]]] = [[None] * n for _ in range(n)]
    res = [[False] * n for _ in range(n)]

    def finder(cx, cy):
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                x, y = cx + dx, cy + dy
                if not (0 <= x < n and 0 <= y < n):
                    continue
                dist = max(abs(dx), abs(dy))
                val = dist not in (2, 4)
                _set_module(m, res, x, y, val)

    finder(3, 3)
    finder(n - 4, 3)
    finder(3, n - 4)

    # 定位图形（时序图形：行 6 / 列 6，偶数索引为深色）
    for i in range(8, n - 8):
        _set_module(m, res, i, 6, i % 2 == 0)
        _set_module(m, res, 6, i, i % 2 == 0)
    # 对齐图形
    centers = ALIGN[version]
    for cy in centers:
        for cx in centers:
            if (cx == 6 and cy == 6) or (cx == 6 and cy == n - 7) or (cx == n - 7 and cy == 6):
                continue
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    dist = max(abs(dx), abs(dy))
                    _set_module(m, res, cx + dx, cy + dy, dist != 1)

    # 预留格式信息区（关键：跳过 (8,6) 与 (6,8)，它们是时序图形，
    # 覆盖会把时序条纹改成白色，导致扫码器无法定位）
    for i in list(range(6)) + [7, 8]:
        _set_module(m, res, i, 8, False)   # 左上横排
        _set_module(m, res, 8, i, False)   # 左上竖排
    for i in range(8):
        _set_module(m, res, n - 1 - i, 8, False)   # 右上横排
    for i in range(7):
        _set_module(m, res, 8, n - 7 + i, False)   # 左下竖排
    _set_module(m, res, 8, n - 8, True)            # 固定深色模块

    # 版本信息（版本 ≥ 7）
    if version >= 7:
        vi = _version_info(version)
        for i in range(18):
            bit = (vi >> i) & 1
            a, b = n - 11 + i % 3, i // 3
            _set_module(m, res, a, b, bool(bit))
            _set_module(m, res, b, a, bool(bit))
    return m, res


def _version_info(version: int) -> int:
    """版本信息 BCH(18,6)，生成多项式 0b1111100100101。"""
    v = version << 12
    g = 0b1111100100101
    for i in range(17, 11, -1):
        if v & (1 << i):
            v ^= g << (i - 12)
    return (version << 12) | v


def _place_data(m, res, bits: List[int], version: int):
    n = _size(version)
    i = 0
    upward = True
    col = n - 1
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(n - 1, -1, -1) if upward else range(n)
        for row in rows:
            for c in (col, col - 1):
                if not res[row][c]:
                    bit = bits[i] if i < len(bits) else 0
                    m[row][c] = bool(bit)
                    i += 1
        upward = not upward
        col -= 2


def _mask_pattern(mask: int, x: int, y: int) -> bool:
    if mask == 0: return (x + y) % 2 == 0
    if mask == 1: return y % 2 == 0
    if mask == 2: return x % 3 == 0
    if mask == 3: return (x + y) % 3 == 0
    if mask == 4: return (y // 2 + x // 3) % 2 == 0
    if mask == 5: return (x * y) % 2 + (x * y) % 3 == 0
    if mask == 6: return ((x * y) % 2 + (x * y) % 3) % 2 == 0
    if mask == 7: return ((x + y) % 2 + (x * y) % 3) % 2 == 0
    return False


def _apply_format(m, version: int, ec: str, mask: int):
    """写入格式信息（15 位 + 1 个固定深色模块）。

    位序按 ISO/IEC 18004：bit0 在 (0,8)，沿左上 L 形排到 bit14 在 (8,0)；
    第二份副本 bit0 在 (8,n-1)，bit8 起转到左下 (n-7,8)…(n-1,8)。
    (6,8) 与 (8,6) 是时序图形，必须跳过。
    """
    n = _size(version)
    data_bits = (EC_BITS[ec] << 3) | mask
    bits = _bch_format(data_bits)
    for i in range(15):
        bit = bool((bits >> i) & 1)
        # 左上竖排（0,8)…(5,8)，跳过 (6,8)，再 (7,8)、(8,8)
        if i < 6:
            m[i][8] = bit
        elif i < 8:
            m[i + 1][8] = bit
        else:
            # 左下 (n-7,8)…(n-1,8)
            m[n - 15 + i][8] = bit
        # 顶部横排 + 右上：(8,n-1)…(8,n-8)，(8,7)，(8,5)…(8,0)
        if i < 8:
            m[8][n - 1 - i] = bit
        elif i == 8:
            m[8][7] = bit
        else:
            m[8][15 - i - 1] = bit
    m[n - 8][8] = True


def _penalty(m: List[List[bool]], n: int) -> int:
    score = 0
    # 规则1：连续同色
    for line in list(m) + [list(col) for col in zip(*m)]:
        run, prev = 1, line[0]
        for v in line[1:]:
            if v == prev:
                run += 1
            else:
                if run >= 5:
                    score += 3 + (run - 5)
                run, prev = 1, v
        if run >= 5:
            score += 3 + (run - 5)
    # 规则2：2x2 同色
    for y in range(n - 1):
        for x in range(n - 1):
            if m[y][x] == m[y][x + 1] == m[y + 1][x] == m[y + 1][x + 1]:
                score += 3
    # 规则3：1:1:3:1:1 模式
    pat1 = [True, False, True, True, True, False, True, False, False, False, False]
    pat2 = list(reversed(pat1))
    for line in list(m) + [list(col) for col in zip(*m)]:
        for i in range(len(line) - 10):
            seg = line[i:i + 11]
            if seg == pat1 or seg == pat2:
                score += 40
    # 规则4：深色比例
    dark = sum(1 for row in m for v in row if v)
    pct = dark * 100 // (n * n)
    score += 10 * (abs(pct - 50) // 5)
    return score


def make_matrix(text: str, ec: str = "M", mask: Optional[int] = None) -> List[List[bool]]:
    ec = ec.upper()
    if ec not in EC_BITS:
        raise ValueError("ec 必须是 L/M/Q/H")
    nbytes = len(text.encode("utf-8"))
    version = _choose_version(nbytes, ec)
    bits = _data_bits(text, version, ec)
    cws = _codewords(bits, version, ec)
    data_bits = _bitstream(cws, version)
    base, res = _build_base(version)
    _place_data(base, res, data_bits, version)

    candidates = [mask] if mask is not None else list(range(8))
    best, best_score = None, None
    for mk in candidates:
        m = [row[:] for row in base]
        for y in range(len(m)):
            for x in range(len(m)):
                if not res[y][x] and m[y][x] is not None and _mask_pattern(mk, x, y):
                    m[y][x] = not m[y][x]
        _apply_format(m, version, ec, mk)
        mm = [[bool(v) for v in row] for row in m]
        s = _penalty(mm, _size(version))
        if best_score is None or s < best_score:
            best, best_score = mm, s
    return best


def to_svg(matrix: List[List[bool]], size: int = 200, margin: int = 4,
           dark: str = "#2B2A33", light: str = "#FFFFFF") -> str:
    n = len(matrix)
    total = n + margin * 2
    scale = size / total
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
             f'viewBox="0 0 {total} {total}" shape-rendering="crispEdges">',
             f'<rect width="{total}" height="{total}" fill="{light}"/>']
    # 合并水平连续段，减少 SVG 节点
    for y, row in enumerate(matrix):
        x = 0
        while x < n:
            if row[x]:
                start = x
                while x < n and row[x]:
                    x += 1
                parts.append(f'<rect x="{start + margin}" y="{y + margin}" '
                             f'width="{x - start}" height="1" fill="{dark}"/>')
            else:
                x += 1
    parts.append("</svg>")
    return "".join(parts)


def to_ascii(matrix: List[List[bool]]) -> str:
    top = "  " + "▄" * (len(matrix) + 2)
    lines = [top]
    for row in matrix:
        lines.append("  █" + "".join("█" if v else " " for v in row) + "█")
    lines.append("  " + "▀" * (len(matrix) + 2))
    return "\n".join(lines)


if __name__ == "__main__":
    import sys
    content = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000/#/card/A"
    mat = make_matrix(content, "M")
    print(f"内容: {content}\n版本: {(len(mat) - 17) // 4}  尺寸: {len(mat)}x{len(mat)}")
    print(to_ascii(mat))
