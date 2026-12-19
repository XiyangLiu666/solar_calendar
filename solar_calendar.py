"""卫星网络日凌历 | Walker Delta
首次缺少依赖时，联网自动安装至用户目录的独立环境。
启动界面：python solar_calendar.py
无需外部脚本、图片或星历文件。
"""

from __future__ import annotations

import csv
import json
import math
import os
import shutil
import sys
import tempfile
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path


def _check_runtime():
    """优先使用可用的解释器。仅在需要时为本程序创建独立环境。"""
    import subprocess
    import sysconfig

    requirements = ("numpy>=1.24,<3", "PySide6-Essentials>=6.5,<7")
    probe = """
import numpy, PySide6
from PySide6.QtCore import QDate, QProcess, Signal
from PySide6.QtGui import QFontDatabase, QPainterPath
from PySide6.QtWidgets import QApplication
from PySide6.QtSvg import QSvgRenderer
if tuple(map(int,numpy.__version__.split('.')[:2])) < (1,24):
    raise ImportError("NumPy 需要 1.24 或更高版本")
if tuple(map(int,PySide6.__version__.split('.')[:2])) < (6,5):
    raise ImportError("PySide6 需要 6.5 或更高版本")
"""
    try:
        exec(probe, {})
        return
    except (ImportError, OSError, RuntimeError) as exc:
        reason = str(exc)
    if os.environ.get("SOLAR_CALENDAR_RELAUNCHED"):
        raise RuntimeError("切换环境后仍无法加载依赖。\n" + reason)
    if sys.version_info < (3, 9):
        raise RuntimeError("请使用 64 位 Python 3.11 或 3.12 运行。")

    env = os.environ.copy()
    for name in (
        "PYTHONHOME",
        "PYTHONPATH",
        "QT_PLUGIN_PATH",
        "QT_QPA_PLATFORM_PLUGIN_PATH",
        "PIP_TARGET",
        "PIP_PREFIX",
        "PIP_USER",
        "VIRTUAL_ENV",
    ):
        env.pop(name, None)
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONUTF8"] = "1"
    env["SOLAR_CALENDAR_RELAUNCHED"] = "1"
    home = Path.home()
    tag = f"{sys.implementation.cache_tag}-{sysconfig.get_platform()}"
    folder = home / ".solar_calendar" / tag
    relative = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    private = folder / relative
    script = str(Path(__file__).resolve())

    def report(message):
        if sys.stdout is not None:
            print(message, flush=True)

    def verify(python):
        if not python.is_file():
            return False
        try:
            child = subprocess.run(
                [str(python), "-I", "-c", probe],
                env=env,
                capture_output=True,
                timeout=60,
            )
            return child.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    def launch(python):
        report(f"正在使用 {python} 启动日凌历。")
        args = [str(python), "-I", "-X", "utf8", script, *sys.argv[1:]]
        if os.name == "nt":
            raise SystemExit(subprocess.call(args, env=env))
        os.execve(str(python), args, env)

    candidates = [private]
    for prefix in ("anaconda3", "miniconda3"):
        candidates.append(
            home / prefix / ("python.exe" if os.name == "nt" else "bin/python")
        )
    for candidate in candidates:
        if verify(candidate):
            launch(candidate)

    report("首次运行需要准备依赖，完成后会自动打开日凌历。")
    report(f"程序专用环境位于 {folder}")
    folder.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    log = folder.parent / "install.log"
    with log.open("w", encoding="utf-8") as file:

        def run(args):
            child = subprocess.run(args, env=env, stdout=file, stderr=subprocess.STDOUT)
            if child.returncode:
                raise RuntimeError(
                    "自动安装未完成。请检查网络连接、磁盘空间及 Python 的 venv 支持，"
                    "然后重新运行程序。\n安装日志保存在 " + str(log)
                )

        # venv 可在上次下载中断后再次执行，不清空用户目录。
        run([sys.executable, "-I", "-m", "venv", str(folder)])
        report("正在下载并安装 NumPy 和 PySide6 界面组件，请稍候…")
        pip = [
            str(private),
            "-I",
            "-m",
            "pip",
            "--disable-pip-version-check",
            "--no-input",
            "install",
            "--only-binary=:all:",
            "--timeout",
            "45",
            "--retries",
            "3",
        ]
        run(pip + list(requirements))
        if not verify(private):
            run(pip + ["--force-reinstall", *requirements])
            run([str(private), "-I", "-c", probe])
    launch(private)


if __name__ == "__main__":
    try:
        _check_runtime()
    except (OSError, RuntimeError) as error:
        if sys.stderr is not None:
            print(error, file=sys.stderr)
        if "--worker" not in sys.argv and (
            sys.stderr is None or not sys.stderr.isatty()
        ):
            try:
                from tkinter import Tk, messagebox

                root = Tk()
                root.withdraw()
                messagebox.showerror("日凌历启动失败", str(error))
                root.destroy()
            except Exception:
                pass
        raise SystemExit(1)

import numpy as np
from PySide6.QtCore import QLocale, QDate, QPointF, QProcess, QRectF, Qt, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QFontDatabase,
    QFontMetricsF,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

MU = 398600.4418  # km^3/s^2
R_E = 6378.137  # km
J2 = 1.08262668e-3
TWO_PI = 2.0 * np.pi
STRATEGIES = ("MPDCS", "MEACS", "NSCS")


# ----------------------------------------------------------------------------
# 时间、太阳、地球自转
# ----------------------------------------------------------------------------
def datetime_to_jd(dt: datetime) -> float:
    return (dt - datetime(2000, 1, 1, 12)).total_seconds() / 86400.0 + 2451545.0


def _sun_lambda_eps(jd):
    jd = np.asarray(jd, dtype=float)
    T = (jd - 2451545.0) / 36525.0
    L = np.deg2rad(280.460 + 36000.771 * T)
    M = np.deg2rad(357.529 + 35999.050 * T)
    eps = np.deg2rad(23.439 - 0.013 * T)
    lam = L + np.deg2rad(1.915) * np.sin(M) + np.deg2rad(0.020) * np.sin(2 * M)
    return lam, eps


def sun_unit_vector(jd) -> np.ndarray:
    """地心惯性系太阳单位向量 (..., 3)"""
    lam, eps = _sun_lambda_eps(jd)
    return np.stack(
        [np.cos(lam), np.cos(eps) * np.sin(lam), np.sin(eps) * np.sin(lam)], axis=-1
    )


def sun_declination_deg(jd):
    lam, eps = _sun_lambda_eps(jd)
    return np.rad2deg(np.arcsin(np.sin(eps) * np.sin(lam)))


def sun_ecliptic_longitude_deg(jd):
    lam, _ = _sun_lambda_eps(jd)
    return np.mod(np.rad2deg(lam), 360.0)


def gmst_rad(jd) -> np.ndarray:
    jd = np.asarray(jd, dtype=float)
    return np.deg2rad(np.mod(280.46061837 + 360.98564736629 * (jd - 2451545.0), 360.0))


def _plane_frame(raan, cos_i, sin_i):
    c, s = np.cos(raan), np.sin(raan)
    Pv = np.stack([c, s, np.zeros_like(c)], axis=-1)
    Qv = np.stack([-s * cos_i, c * cos_i, np.full_like(c, sin_i)], axis=-1)
    return Pv, Qv


def _link_coeffs(OA, OB, delta, cos_i, sin_i):
    """d(u) = C1 cos u + C2 sin u（单位半径），OA/OB 可广播，delta 为 B 相对 A 的纬度幅角差"""
    PA, QA = _plane_frame(OA, cos_i, sin_i)
    PB, QB = _plane_frame(OB, cos_i, sin_i)
    cd = np.cos(delta)[..., None]
    sd = np.sin(delta)[..., None]
    C1 = PA - PB * cd - QB * sd
    C2 = QA + PB * sd - QB * cd
    return C1, C2


# ----------------------------------------------------------------------------
# 星座
# ----------------------------------------------------------------------------
@dataclass
class WalkerConstellation:
    name: str
    N: int
    P: int
    F: int
    h: float  # km
    inc: float  # deg
    raan0: float = 0.0
    raan_spread: float = 360.0
    j2: bool = True

    def __post_init__(self):
        if self.N % self.P:
            raise ValueError("N 必须能被 P 整除")
        self.S = self.N // self.P
        self.a = R_E + self.h
        self.n = np.sqrt(MU / self.a**3)
        i = np.deg2rad(self.inc)
        self.cos_i, self.sin_i = np.cos(i), np.sin(i)
        if self.j2:
            k = 0.75 * J2 * (R_E / self.a) ** 2
            self.raan_dot = -2.0 * k * self.n * self.cos_i
            self.u_dot = k * self.n * (4.0 - 5.0 * self.sin_i**2) + self.n * (
                1.0 + k * (2.0 - 3.0 * self.sin_i**2)
            )
        else:
            self.raan_dot = 0.0
            self.u_dot = self.n
        self.T_rev = TWO_PI / self.u_dot
        planes = np.arange(self.P)
        slots = np.arange(self.S)
        self.raan_init = np.deg2rad(self.raan0 + self.raan_spread * planes / self.P)
        self.u_init = (
            TWO_PI * slots[None, :] / self.S
            + TWO_PI * self.F * planes[:, None] / self.N
        )

    @property
    def label(self):
        return f"{self.name} {self.N}/{self.P}/{self.F}"

    def describe(self) -> str:
        return (
            f"{self.name}: N={self.N}, P={self.P}, S={self.S}, F={self.F}, h={self.h} km, "
            f"i={self.inc} deg, T_rev={self.T_rev:.2f} s, J2={'on' if self.j2 else 'off'}, "
            f"dRAAN/dt={np.rad2deg(self.raan_dot) * 86400:.3f} deg/day"
        )

    def unit_position_eci(self, plane, slot, t):
        plane = np.asarray(plane)
        slot = np.asarray(slot)
        t = np.asarray(t, dtype=float)
        raan = self.raan_init[plane] + self.raan_dot * t
        u = self.u_init[plane, slot] + self.u_dot * t
        Pv, Qv = _plane_frame(raan, self.cos_i, self.sin_i)
        return Pv * np.cos(u)[..., None] + Qv * np.sin(u)[..., None]

    def latlon(self, plane, slot, t, jd0):
        r = self.unit_position_eci(plane, slot, t)
        g = gmst_rad(jd0 + np.asarray(t, dtype=float) / 86400.0)
        lon = np.arctan2(r[..., 1], r[..., 0]) - g
        lon = (np.rad2deg(lon) + 180.0) % 360.0 - 180.0
        lat = np.rad2deg(np.arcsin(np.clip(r[..., 2], -1, 1)))
        return lat, lon

    # ---- 异轨候选邻星的几何 ----
    def _inter_pair(self, k):
        """平面 0 -> 平面 1、slot 偏移 k 的 (OA, OB, delta)"""
        delta = self.u_init[1 % self.P, k % self.S] - self.u_init[0, 0]
        return self.raan_init[0], self.raan_init[1 % self.P], delta

    def theta_inter_deg(self, k, regions=None, n_u=72000):
        """异轨链路赤道夹角 Theta_inter（论文式 8），对偏移 k 的邻星数值求最大值；
        regions 给定时只统计该邻星实际连接的 u 区间（NSCS）"""
        OA, OB, delta = self._inter_pair(k)
        C1, C2 = _link_coeffs(
            np.array(OA), np.array(OB), np.array(delta), self.cos_i, self.sin_i
        )
        u = np.linspace(0, TWO_PI, n_u, endpoint=False)
        if regions is not None:
            u = u[np.any([(u >= a) & (u < b) for a, b in regions], axis=0)]
        d = C1 * np.cos(u)[:, None] + C2 * np.sin(u)[:, None]
        return float(
            np.rad2deg(np.arcsin(np.max(np.abs(d[:, 2]) / np.linalg.norm(d, axis=1))))
        )

    def nearest_regions(self, cands=(-2, -1, 0, 1), n_u=72000):
        """NSCS：A 星纬度幅角 u 上各候选邻星为最近邻的区间 {k: [(u0,u1),...]}（结果缓存）"""
        cache = self.__dict__.setdefault("_nr_cache", {})
        if (cands, n_u) not in cache:
            cache[(cands, n_u)] = self._nearest_regions(cands, n_u)
        return cache[(cands, n_u)]

    def _nearest_regions(self, cands, n_u):
        u = np.linspace(0, TWO_PI, n_u, endpoint=False)
        dist = []
        for k in cands:
            OA, OB, delta = self._inter_pair(k)
            C1, C2 = _link_coeffs(
                np.array(OA), np.array(OB), np.array(delta), self.cos_i, self.sin_i
            )
            d = C1 * np.cos(u)[:, None] + C2 * np.sin(u)[:, None]
            dist.append(np.einsum("uk,uk->u", d, d))
        lab = np.array(cands)[np.argmin(np.array(dist), axis=0)]
        du = TWO_PI / n_u
        edges = np.flatnonzero(np.diff(lab)) + 1
        starts = np.r_[0, edges]
        ends = np.r_[edges, n_u]
        reg = {k: [] for k in cands}
        for s, e in zip(starts, ends):
            reg[int(lab[s])].append((s * du, e * du))
        return {k: v for k, v in reg.items() if v}

    # ---- 链路族 ----
    def link_families(self, strategy="MPDCS", inter_wrap=None) -> dict:
        """链路族：同一轨道面、同一类型/候选邻星的所有链路共用几何系数"""
        if inter_wrap is None:
            inter_wrap = abs(self.raan_spread - 360.0) < 1e-9
        P, S, F = self.P, self.S, self.F
        strategy = strategy.upper()
        if strategy == "MPDCS":
            cands = [0]
        elif strategy == "MEACS":
            cands = [0] if self.theta_inter_deg(0) <= self.theta_inter_deg(-1) else [-1]
        elif strategy == "NSCS":
            cands = sorted(self.nearest_regions().keys())
        else:
            raise ValueError(f"未知策略 {strategy}")
        rows = [(0, i, i, 1, 0) for i in range(P)]  # 同轨
        for k in cands:  # 异轨
            for i in range(P):
                if i < P - 1:
                    rows.append((1, i, i + 1, k, k))
                elif inter_wrap:
                    rows.append((1, i, 0, F + k, k))
        arr = np.array(rows, dtype=int)
        fam = dict(
            type=arr[:, 0],
            planeA=arr[:, 1],
            planeB=arr[:, 2],
            shift=arr[:, 3],
            cand=arr[:, 4],
        )
        fam["delta"] = (
            self.u_init[fam["planeB"], fam["shift"] % S] - self.u_init[fam["planeA"], 0]
        )
        fam["strategy"] = strategy
        fam["cands"] = cands
        fam["regions"] = self.nearest_regions() if strategy == "NSCS" else None
        fam["theta_inter_deg"] = max(
            self.theta_inter_deg(
                k, None if fam["regions"] is None else fam["regions"][k]
            )
            for k in cands
        )
        return fam


# ----------------------------------------------------------------------------
# 解析核心
# ----------------------------------------------------------------------------
def _lobes(const, fam, t_mid, jd0, cos_fov):
    s = sun_unit_vector(jd0 + t_mid / 86400.0)
    dO = const.raan_dot * t_mid
    OA = const.raan_init[fam["planeA"]][None, :] + dO[:, None]
    OB = const.raan_init[fam["planeB"]][None, :] + dO[:, None]
    C1, C2 = _link_coeffs(OA, OB, fam["delta"][None, :], const.cos_i, const.sin_i)
    p = np.einsum("wk,wfk->wf", s, C1)
    q = np.einsum("wk,wfk->wf", s, C2)
    c2 = cos_fov**2
    A = p * p - c2 * np.einsum("wfk,wfk->wf", C1, C1)
    B = p * q - c2 * np.einsum("wfk,wfk->wf", C1, C2)
    C = q * q - c2 * np.einsum("wfk,wfk->wf", C2, C2)
    K = 0.5 * (A + C)
    X = 0.5 * (A - C)
    R = np.hypot(X, B)
    psi = np.arctan2(B, X)
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = np.where(R > 0, -K / R, np.inf)
    valid = ratio < 1.0
    alpha = np.arccos(np.clip(ratio, -1.0, 1.0))
    c1 = 0.5 * psi
    center = np.stack([c1, c1 + np.pi], axis=-1)
    endB1 = ((p * np.cos(c1) + q * np.sin(c1)) > 0).astype(np.int64)
    endB = np.stack([endB1, 1 - endB1], axis=-1)
    return center, 0.5 * alpha, valid, endB


def _merge_intervals(key, start, end, span):
    if key.size == 0:
        return key, start, end
    order = np.lexsort((start, key))
    key, start, end = key[order], start[order], end[order]
    off = key.astype(float) * span
    s2, e2 = start + off, end + off
    cm = np.maximum.accumulate(e2)
    new = np.ones(len(s2), dtype=bool)
    new[1:] = s2[1:] > cm[:-1]
    idx = np.flatnonzero(new)
    return key[idx], s2[idx] - off[idx], np.maximum.reduceat(e2, idx) - off[idx]


def _clip_to_u_regions(const, f_i, slot, st, en, fam):
    """NSCS：把候选族事件裁剪到该候选为最近邻的 u 区间"""
    regions = fam["regions"]
    keep_f, keep_slot, keep_s, keep_e, keep_idx = [], [], [], [], []
    base = np.arange(f_i.size)
    is_inter = fam["type"][f_i] == 1
    # 同轨族不裁剪
    keep_f.append(f_i[~is_inter])
    keep_slot.append(slot[~is_inter])
    keep_s.append(st[~is_inter])
    keep_e.append(en[~is_inter])
    keep_idx.append(base[~is_inter])
    for k, ivs in regions.items():
        m = is_inter & (fam["cand"][f_i] == k)
        if not m.any():
            continue
        fi, sl, s0, e0, ix = f_i[m], slot[m], st[m], en[m], base[m]
        u0 = np.mod(const.u_init[fam["planeA"][fi], sl] + const.u_dot * s0, TWO_PI)
        u1 = u0 + (e0 - s0) * const.u_dot
        for a, b in ivs:
            for shift in (0.0, TWO_PI):
                lo = np.maximum(u0, a + shift)
                hi = np.minimum(u1, b + shift)
                ok = hi > lo
                keep_f.append(fi[ok])
                keep_slot.append(sl[ok])
                keep_idx.append(ix[ok])
                keep_s.append(s0[ok] + (lo[ok] - u0[ok]) / const.u_dot)
                keep_e.append(s0[ok] + (hi[ok] - u0[ok]) / const.u_dot)
    return (
        np.concatenate(keep_f),
        np.concatenate(keep_slot),
        np.concatenate(keep_s),
        np.concatenate(keep_e),
        np.concatenate(keep_idx),
    )


def compute_sun_outage(
    const,
    epoch,
    duration_days,
    fov_deg,
    windows_per_rev,
    chunk_windows,
    window_range,
    families,
):
    """计算指定窗口范围内的日凌事件，返回两端卫星、起止时刻、轨道面及链路类型。"""
    jd0 = datetime_to_jd(epoch)
    duration = duration_days * 86400.0
    cos_fov = np.cos(np.deg2rad(fov_deg))
    fam = families
    S = const.S
    L = const.T_rev / windows_per_rev
    W = int(np.ceil(duration / L))
    margin = 0.05 * L
    t_all = np.arange(W) * L

    out_f, out_slot, out_end, out_s, out_d = [], [], [], [], []
    # 分批时保留全年绝对窗口编号，避免重置轨道相位。
    first, last = window_range or (0, W)
    for c0 in range(max(first, 0), min(last, W), chunk_windows):
        tk = t_all[c0 : min(c0 + chunk_windows, last)]
        center, hw, valid, endB = _lobes(const, fam, tk + 0.5 * L, jd0, cos_fov)
        vw, vf = np.nonzero(valid)
        if vw.size == 0:
            continue
        vw = np.repeat(vw, 2)
        vf = np.repeat(vf, 2)
        vl = np.tile([0, 1], vw.size // 2)
        c = center[vw, vf, vl]
        h = hw[vw, vf]
        e = endB[vw, vf, vl]
        t0 = tk[vw]
        uA = const.u_init[fam["planeA"][vf]] + const.u_dot * t0[:, None]
        t_in = t0[:, None] + np.mod((c - h)[:, None] - uA, TWO_PI) / const.u_dot
        cand = np.stack([t_in, t_in - const.T_rev], axis=-1)
        dur = (2.0 * h / const.u_dot)[:, None, None]
        lo = t0 - margin
        lo[(c0 + vw) == 0] = -np.inf
        keep = (
            (cand >= lo[:, None, None])
            & (cand < (t0 + L)[:, None, None])
            & (cand + dur > 0.0)
            & (cand < duration)
        )
        kv, ks, kc = np.nonzero(keep)
        out_f.append(vf[kv])
        out_slot.append(ks)
        out_end.append(e[kv])
        out_s.append(cand[kv, ks, kc])
        out_d.append(dur[kv, 0, 0])

    if out_f:
        f_i = np.concatenate(out_f)
        slot = np.concatenate(out_slot)
        endflag = np.concatenate(out_end)
        st = np.concatenate(out_s)
        en = st + np.concatenate(out_d)
    else:
        f_i = slot = endflag = np.zeros(0, np.int64)
        st = en = np.zeros(0)

    key = (f_i * S + slot) * 2 + endflag
    key, st, en = _merge_intervals(key, st, en, duration + 4 * const.T_rev)
    endflag = key % 2
    f_i = (key // 2) // S
    slot = (key // 2) % S

    if fam["regions"] is not None:
        f_i, slot, st, en, idx = _clip_to_u_regions(const, f_i, slot, st, en, fam)
        endflag = endflag[idx]

    st = np.clip(st, 0.0, duration)
    en = np.clip(en, 0.0, duration)
    ok = en > st + 1e-6
    f_i, slot, endflag, st, en = f_i[ok], slot[ok], endflag[ok], st[ok], en[ok]

    ltype = fam["type"][f_i]
    planeA = fam["planeA"][f_i]
    planeB = fam["planeB"][f_i]
    slotB = (slot + fam["shift"][f_i]) % S
    return planeA * S + slot, planeB * S + slotB, st, en, planeA, ltype


def daily_peaks(sa, sb, start, end, days):
    """全网去重链路的并发峰值。事件区间左闭右开，同一时刻批量更新。"""
    if len(start) == 0:
        return np.zeros(days, dtype=int)
    key = np.minimum(sa, sb).astype(np.int64) << 32 | np.maximum(sa, sb)
    order = np.lexsort((start, key))
    key, s, e = key[order], start[order], end[order]
    # 每条链路单独合并重叠区间，防止两端或重复事件被重复计数。
    bounds = np.r_[0, np.flatnonzero(np.diff(key)) + 1, len(s)]
    first = np.ones(len(s), dtype=bool)
    for a, b in zip(bounds, bounds[1:]):
        first[a + 1 : b] = s[a + 1 : b] > np.maximum.accumulate(e[a : b - 1])
    idx = np.flatnonzero(first)
    s, e = s[idx], np.maximum.reduceat(e, idx)
    times = np.r_[s, e, np.arange(days) * 86400.0]
    delta = np.r_[np.ones(len(s), int), -np.ones(len(e), int), np.zeros(days, int)]
    order = times.argsort()
    t = times[order]
    idx = np.r_[0, np.flatnonzero(np.diff(t)) + 1]
    count = np.add.reduceat(delta[order], idx).cumsum()
    day = (t[idx] // 86400).astype(int)
    valid = (day >= 0) & (day < days)
    peaks = np.zeros(days, int)
    np.maximum.at(peaks, day[valid], count[valid])
    return peaks


DEFAULT = dict(
    year=2025,
    N=1600,
    P=32,
    F=1,
    h=1110,
    inc=53.8,
    raan0=0,
    fov=3,
    windows=8,
    strategy="MPDCS",
    j2=False,
)
BASE = "全年日凌历"
CSV = "每日轨道面.csv"


def validate(cfg):
    n, p = cfg["N"], cfg["P"]
    if n % p:
        raise ValueError("卫星总数 N 必须能被轨道面数 P 整除。")
    if n // p < 3:
        raise ValueError("每个轨道面至少需要 3 颗卫星。")
    if not 0 <= cfg["F"] < p:
        raise ValueError("相位因子 F 应满足 0 ≤ F < P。")
    if cfg["strategy"] not in ("MPDCS", "NSCS", "MEACS"):
        raise ValueError("连接策略无效。")


def compute(cfg, folder, progress=print):
    validate(cfg)
    folder.mkdir(exist_ok=True, parents=True)
    epoch = datetime(cfg["year"], 1, 1)
    days = (epoch.replace(year=epoch.year + 1) - epoch).days
    const = WalkerConstellation(
        "Walker Delta",
        **{k: cfg[k] for k in ("N", "P", "F", "h", "inc", "raan0")},
        j2=cfg.get("j2", False),
    )
    strategy = cfg["strategy"]
    fam = const.link_families(strategy)
    w = cfg["windows"]
    span = const.T_rev / w
    rows = []
    # 两侧各多算一个轨道周期，再仅取当前批次内的事件。
    batch = max(1, min(24, int(25000 / (cfg["N"] * max(1, cfg["fov"] / 3)))))
    chunk = max(2, min(500, 400000 // cfg["N"]))
    for lo in range(0, days, batch):
        hi = min(lo + batch, days)
        a, b = lo * 86400, hi * 86400
        bounds = (math.floor(a / span) - w - 2, math.ceil(b / span) + w + 2)
        sa, sb, s, e, planes, kind = compute_sun_outage(
            const, epoch, days, cfg["fov"], w, chunk, bounds, fam
        )
        valid = (s < b) & (e > a)
        start = np.maximum(s[valid], a) - a
        end = np.minimum(e[valid], b) - a
        peaks = daily_peaks(sa[valid], sb[valid], start, end, hi - lo)
        # 记录每个半开区间覆盖的所有自然日，差分后按日累加。
        diff = np.zeros((2, const.P, hi - lo + 1), dtype=np.int64)
        ids = kind[valid], planes[valid]
        np.add.at(diff, (*ids, (start // 86400).astype(int)), 1)
        np.add.at(diff, (*ids, np.ceil(end / 86400).astype(int)), -1)
        groups = np.cumsum(diff[:, :, :-1], axis=2) > 0
        for j in range(hi - lo):
            sets = [(np.flatnonzero(g[:, j]) + 1).tolist() for g in groups]
            rows.append(
                [
                    (epoch + timedelta(days=lo + j)).date().isoformat(),
                    *[" ".join(map(str, x)) for x in sets],
                    *map(len, sets),
                    int(peaks[j]),
                ]
            )

        progress(int(94 * hi / days))
    with (folder / CSV).open("w", encoding="utf-8-sig", newline="") as f:
        out = csv.writer(f)
        out.writerow(
            [
                "日期",
                "同轨编号",
                "异轨编号",
                "同轨面数",
                "异轨面对数",
                "同时中断链路数峰值",
            ]
        )
        out.writerows(rows)
    (folder / "参数.json").write_text(
        json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    progress(96)
    with (folder / "daily_planes.csv").open("w", encoding="utf-8-sig", newline="") as f:
        out = csv.writer(f)
        out.writerow(
            [
                "date_utc",
                "intra_planes",
                "inter_first_planes",
                "intra_count",
                "inter_count",
                "peak_links",
            ]
        )
        out.writerows(rows)
    draw(folder, cfg)
    progress(98)
    draw(folder, cfg, english=True)
    progress(100)


# ---------- 字体与矢量绘图 ----------
def fonts():
    families = {name.casefold(): name for name in QFontDatabase.families()}

    def choose(names):
        return next(
            (families[n.casefold()] for n in names if n.casefold() in families),
            QApplication.font().family(),
        )

    chinese = choose(
        [
            "SimSun",
            "宋体",
            "Songti SC",
            "Noto Serif CJK SC",
            "Source Han Serif SC",
            "Microsoft YaHei",
            "PingFang SC",
            "Noto Sans CJK SC",
            "WenQuanYi Zen Hei",
        ]
    )
    latin = choose(["Times New Roman", "Liberation Serif", "DejaVu Serif"])
    return chinese, latin


@lru_cache(maxsize=256)
def font_for(family, size, bold=False):
    f = QFont(family)
    f.setBold(bold)
    f.setPixelSize(max(1, size))
    return f


def outline(word, font):
    """转换为矢量轮廓，接收者查看导出图时无需安装相同字体。"""
    path = QPainterPath()
    path.addText(0, 0, font, word)
    d = []
    i = 0
    while i < path.elementCount():
        el = path.elementAt(i)
        if el.isCurveTo():
            b = path.elementAt(i + 1)
            c = path.elementAt(i + 2)
            d.append(f"C{el.x:.3f} {el.y:.3f} {b.x:.3f} {b.y:.3f} {c.x:.3f} {c.y:.3f}")
            i += 3
        else:
            d.append(("M" if el.isMoveTo() else "L") + f"{el.x:.3f} {el.y:.3f}")
            i += 1
    return "".join(d), path.boundingRect().center().y()


class Vector:
    def __init__(self, height=3280):
        self.items = [
            '<svg xmlns="http://www.w3.org/2000/svg" width="2740" height="3280" viewBox="0 0 2740 3280">',
            '<rect width="2740" height="3280" fill="#FFFFFF"/>',
        ]

        self.items = [v.replace("3280", str(height)) for v in self.items]

    def line(self, points, fill, width):
        (x, y), (u, v) = points
        self.items.append(
            f'<path d="M{x},{y} L{u},{v}" stroke="{fill}" stroke-width="{width}"/>'
        )

    def rectangle(self, bounds, fill, radius=0):
        x, y, u, v = bounds
        self.items.append(
            f'<rect x="{x}" y="{y}" width="{u - x}" height="{v - y}" rx="{radius}" fill="{fill}"/>'
        )

    def word(self, x, y, word, font, color):
        d, cy = outline(word, font)
        if d:
            self.items.append(
                f'<path transform="translate({x} {y - cy})" fill="{color}" d="{d}"/>'
            )

    def save(self, base):
        svg = chr(10).join(self.items + ["</svg>"])
        base.with_suffix(".svg").write_text(svg, encoding="utf-8")
        renderer = QSvgRenderer(svg.encode())
        if not renderer.isValid():
            raise ValueError("SVG 文件渲染失败")
        im = QImage(renderer.defaultSize(), QImage.Format.Format_RGB32)
        im.fill(0xFFFFFFFF)
        painter = QPainter(im)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(painter)
        painter.end()
        im.setDotsPerMeterX(15748)
        im.setDotsPerMeterY(15748)
        if not im.save(str(base.with_suffix(".png"))):
            raise OSError("无法保存 PNG")


def runs(matrix):
    """合并同一编号的连续日期，返回从零起算的左闭右开区间。"""
    intervals = []
    for m, row in enumerate(matrix, start=1):
        bounds = np.flatnonzero(np.diff(np.r_[False, row, False]))
        intervals.extend((int(a), int(b), m) for a, b in bounds.reshape(-1, 2))
    return sorted(intervals)


COLORS = ["#F3F8F8", "#D6E7E5", "#B7D4D2", "#99C3BF", "#7AB0AB", "#5C9E98", "#3D8C85"]


def legend(dr, txt, fontpath, digits, top, limits=None, english=False):
    C, blue, orange, colors = 1370, "#2B5C8F", "#C84B31", COLORS
    for x, color, sample, name in [
        (
            230 if english else 412,
            blue,
            "n",
            "Intra-plane outage on n" if english else "n轨上同轨链路中断",
        ),
        (
            1280 if english else 1370,
            orange,
            "n-m",
            "Inter-plane outage between n and m"
            if english
            else "n轨与m轨之间异轨链路中断",
        ),
    ]:
        dr.rectangle((x, top + 0, x + 220, top + 70), fill=color)
        txt(x + 110, top + 35, sample, 58, "white")
        width = sum(
            QFontMetricsF(
                font_for(
                    fontpath if ord(ch) >= 0x3000 else digits, 56, ord(ch) < 0x3000
                )
            ).horizontalAdvance(ch)
            for ch in name
        )
        txt(x + 268 + width / 2, top + 35, name, 56)
    txt(
        C,
        top + 196,
        "Daily peak of simultaneous link outages"
        if english
        else "每日同时中断链路数峰值（条）",
        57,
    )
    for j, color in enumerate(colors):
        x = C + (j - 3) * 300
        dr.rectangle((x - 144, top + 266, x + 144, top + 316), fill=color)
        if limits is None:
            if j in (0, len(colors) - 1):
                txt(x, top + 381, "低" if j == 0 else "高", 58)
        else:
            txt(x, top + 381, "0" if j == 0 else f"{limits[j - 1] + 1}–{limits[j]}", 58)


def draw(folder, meta, english=False):
    with (folder / "每日轨道面.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    year = int(rows[0]["日期"][:4])
    days = len(rows)
    peaks = [int(row["同时中断链路数峰值"]) for row in rows]
    groups = [
        [[int(s) for s in row[key].split()] for row in rows]
        for key in ("同轨编号", "异轨编号")
    ]
    planes = max((m for group in groups for ids in group for m in ids), default=1)
    A, B = np.zeros((2, planes, days), dtype=bool)
    for matrix, group in zip((A, B), groups):
        for j, ids in enumerate(group):
            for m in ids:
                matrix[m - 1, j] = True
    fontpath, digits = fonts()
    C = 1370
    dr = Vector()
    perturbation = meta.get("j2", False)
    state = (
        ("J2 on" if perturbation else "J2 off")
        if english
        else ("J2 开启" if perturbation else "J2 关闭")
    )
    title = "Solar outage calendar" if english else "卫星网络日凌历"
    dr.items.insert(1, f"<title>{title} {year} · {state}</title>")
    # 同轨用深海蓝，异轨用砖红色。
    ink = "#000000"
    blue = "#2B5C8F"
    orange = "#C84B31"
    gray = "#666872"

    def pt(t, r):
        a = 2 * np.pi * t / days
        return C + r * np.sin(a), C - r * np.cos(a)

    def txt(x, y, s, size, col=ink):
        from itertools import groupby

        parts = []
        for chinese, chars in groupby(s, key=lambda ch: ord(ch) >= 0x3000):
            font = font_for(fontpath if chinese else digits, size, not chinese)
            word = "".join(chars)
            parts.append((word, font, QFontMetricsF(font).horizontalAdvance(word)))
        left = x - sum(w for _, _, w in parts) / 2
        for word, font, width in parts:
            dr.word(left, y, word, font, col)
            left += width

    def arc(r, a, b, col, w):
        radius = r - w / 2
        style = f'fill="none" stroke="{col}" stroke-width="{w}"'
        if b - a >= days:
            dr.items.append(f'<circle cx="{C}" cy="{C}" r="{radius}" {style}/>')
        else:
            x, y = pt(a, radius)
            u, v = pt(b, radius)
            dr.items.append(
                f'<path d="M{x},{y} A{radius},{radius} 0 {int(b - a > days / 2)} 1 {u},{v}" {style}/>'
            )

    months = [date(year, i, 1).timetuple().tm_yday - 1 for i in range(1, 13)] + [days]
    for i, (a, b) in enumerate(zip(months, months[1:])):
        dr.line([pt(a, 356), pt(a, 1250)], fill="#bfcbd2", width=3)
        txt(
            *pt((a + b) / 2, 1300),
            "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[i]
            if english
            else f"{i + 1}月",
            54,
        )
        arc(1218, a, b, ink, 3)
        for t in range(a, b):
            big = t - a in [0, 9, 19]
            dr.line(
                [pt(t, 1218), pt(t, 1246 if big else 1230)],
                fill=gray,
                width=3 if big else 2,
            )
            if big:
                txt(*pt(t, 1189), str(t - a + 1), 36)
    # 分区宽度固定，径向层数由当天最多出现的编号数量决定。
    for X, inner, outer, col in [(B, 355, 931, orange), (A, 936, 1040, blue)]:
        layers = max(1, int(X.sum(axis=0).max()))
        step = (outer - inner) / layers
        w = max(1, round(step * 0.9))
        base = inner + step - (step - w) / 2
        fs = min(44, max(10, int(w * 0.94)))
        arc(outer, 0, days, "#c7d2d9", 2)
        ends = []
        check = np.zeros_like(X)
        for a, b, m in runs(X):
            k = next((k for k, end in enumerate(ends) if end <= a), len(ends))
            if k == len(ends):
                ends.append(b)
            ends[k] = b
            check[m - 1, a:b] = 1
            r = round(base + step * k)
            arc(r, a + 0.055, b - 0.055, col, w)
            if X is B:
                # 从 A 端编号恢复两端面号，沿弧切线居中，反向半圈转正。
                label = f"{m}-{m % meta['P'] + 1}"
                mid = a + (b - a) * (0.25 if k % 2 else 0.75)
                angle = mid * 360 / days
                size = min(
                    29,
                    int((b - a) * 6.28 * r / days * 0.44 / (len(label) * 0.51)),
                    int(w * 1.85),
                )
                size = max(1, size)
                font = font_for(digits, size, True)
                width = int(QFontMetricsF(font).horizontalAdvance(label)) + min(
                    8, size // 3
                )
                x, y = pt(mid, r - w / 2)
                rotation = angle - 180 if 90 < angle < 270 else angle
                dr.items.append(
                    f'<g transform="translate({x} {y}) rotate({rotation})">'
                )
                dr.rectangle(
                    (-width / 2, -size * 0.46, width / 2, size * 0.46), orange, 4
                )
                txt(0, 0, label, size, "white")
                dr.items.append("</g>")
            elif b - a == 1:
                txt(
                    *pt(a + 0.5, r - w / 2),
                    str(m),
                    min(fs, max(2, 54 // len(str(m)))),
                    "white",
                )
            else:
                txt(*pt((a + b) / 2, r - w / 2), str(m), fs, "white")
        assert len(ends) == max(X.sum(axis=0)) and np.array_equal(check, X)

    # 峰值与同一天的两类编号共用角度区间，颜色由每日并发数决定。
    colors = COLORS
    limits = [0, 2, 4, 16, 32, 48, max(64, max(peaks))]
    # 合并相邻同色弧段，防止导出时产生细白缝。
    levels = np.searchsorted(limits, peaks)
    start = 0
    for end in range(1, days + 1):
        if end == days or levels[end] != levels[start]:
            arc(1156, start, end, colors[levels[start]], 93)
            start = end
    for t in months[:-1]:
        dr.line([pt(t, 1062), pt(t, 1156)], fill="white", width=4)
    arc(353, 0, days, "#bcccd4", 3)
    center_lines = [
        "Year" if english else "年份",
        str(year) if english else f"{year}年",
        "Constellation" if english else "星座参数",
        f"{meta['N']}/{meta['P']}/{meta['F']}",
        f"{meta['h']:g} km    {meta['inc']:g}°",
        "Link strategy" if english else "链路连接策略",
        meta["strategy"],
        state,
    ]
    for offset, line in zip((-256, -195, -107, -46, 15, 101, 162, 243), center_lines):
        txt(
            C,
            C + offset,
            line,
            min(
                52,
                int(
                    610
                    / max(
                        1,
                        QFontMetricsF(font_for(digits, 52, True)).horizontalAdvance(
                            line
                        ),
                    )
                    * 52
                ),
            )
            if line.isascii() or "km" in line
            else 52,
        )
    legend(dr, txt, fontpath, digits, 2804, limits, english)
    dr.save(folder / ("solar_calendar" if english else BASE))


# ---------- 交互界面 ----------
def output_dir():
    return Path.home() / "SolarCalendar" / "程序结果"


STYLE = """
QWidget {font-size:13px;color:#21374e}
#root {background:#f0f4f8}
#card {background:white;border:1px solid #dfe6ee;border-radius:15px}
#title {font-size:23px;font-weight:700;color:#152e4c}
#head {font-size:16px;font-weight:600;color:#172f4a}
#hint {color:#647991;font-size:12px}
#number {font-size:31px;font-weight:700;color:#24786e}
#blue {color:#2b5c8f;font-weight:600}
#red {color:#b43e27;font-weight:600}
#teal {color:#24786e;font-weight:600}
#warning {color:#b43e27;font-size:12px}
QPushButton, QComboBox,QLineEdit,QDateEdit {background:#fff;border:1px solid #d5dfe9;border-radius:7px;min-height:30px;padding:0 9px}
QComboBox,QDateEdit {padding:0 4px}
QPushButton {font-weight:500}
QPushButton:hover {background:#eaf1fa;border-color:#acc5e0}
QPushButton:pressed {background:#dce7f3}
QLineEdit:focus,QComboBox:focus,QDateEdit:focus {border:1px solid #2b5c8f}
QPushButton#primary {background:#245585;color:white;min-height:39px;font-size:14px;font-weight:600;border:none}
QPushButton#primary:hover {background:#18436c}
QPushButton#light {background:#eaf1f8;color:#234e7d;border:0}
QPushButton:disabled {color:#8f9eae}
QProgressBar {background:#e8eef5;max-height:5px;border:none;border-radius:2px}
QProgressBar::chunk {background:#3d8c85}
QScrollArea {border:0;background:transparent}
#rule {background:#e6ecf2}
"""


def label(s, role="", wrap=False):
    a = QLabel(s)
    a.setObjectName(role)
    a.setWordWrap(wrap)
    return a


def button(text, fn, role=""):
    b = QPushButton(text)
    b.setObjectName(role)
    b.setCursor(Qt.PointingHandCursor)
    b.clicked.connect(lambda: fn())
    return b


def row(parent):
    h = QHBoxLayout()
    h.setSpacing(7)
    parent.addLayout(h)
    return h


def rule(parent):
    a = QFrame()
    a.setObjectName("rule")
    a.setFixedHeight(1)
    parent.addWidget(a)


def card(parent, width=0):
    frame = QFrame()
    frame.setObjectName("card")
    if width:
        frame.setFixedWidth(width)
    parent.addWidget(frame, 0 if width else 1)
    box = QVBoxLayout(frame)
    box.setContentsMargins(17, 17, 17, 17)
    box.setSpacing(12)
    return box


class Calendar(QWidget):
    clicked = Signal(int)

    def __init__(self):
        super().__init__()
        self.img = QImage()
        self.zoom = 1.0
        self.pan = QPointF()
        self.index = 0
        self.days = 365
        self.setMinimumSize(320, 360)
        self.setCursor(Qt.CrossCursor)
        self.down = None

    def load(self, img, days):
        self.cached = None
        self.img = img
        self.days = days
        self.scale(0)

    def rect_image(self):
        scale = min(self.width() / 2740, self.height() / 3280) * self.zoom
        w, h = 2740 * scale, 3280 * scale
        return QRectF(
            (self.width() - w) / 2 + self.pan.x(),
            (self.height() - h) / 2 + self.pan.y(),
            w,
            h,
        )

    def scale(self, factor, pos=None):
        target = min(10, max(1, self.zoom * factor))
        off = (pos or QPointF(self.rect().center())) - QPointF(self.rect().center())
        self.pan = (
            off + (self.pan - off) * (target / self.zoom) if target > 1 else QPointF()
        )
        self.zoom = target
        self.clamp()

    def clamp(self):
        r = self.rect_image()
        x = max(0, (r.width() - self.width()) / 2)
        y = max(0, (r.height() - self.height()) / 2)
        self.pan = QPointF(min(x, max(-x, self.pan.x())), min(y, max(-y, self.pan.y())))
        self.update()

    def wheelEvent(self, e):
        self.scale(1.2 ** (e.angleDelta().y() / 120), e.position())
        e.accept()

    def mousePressEvent(self, e):
        self.down = e.position()
        self.oldpan = self.pan

    def mouseMoveEvent(self, e):
        if self.down is not None and self.zoom > 1:
            self.pan = self.oldpan + e.position() - self.down
            self.clamp()

    def mouseReleaseEvent(self, e):
        if self.down is None:
            return
        click = (e.position() - self.down).manhattanLength() < 6
        self.down = None
        if not click:
            return
        r = self.rect_image()
        v = (e.position() - r.topLeft()) * (2740 / r.width()) - QPointF(1370, 1370)
        if 353 <= math.hypot(v.x(), v.y()) <= 1360:
            self.clicked.emit(
                int((math.atan2(v.x(), -v.y()) % math.tau) * self.days / math.tau)
                % self.days
            )

    def paintEvent(self, e):
        if self.img.isNull():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.setRenderHint(QPainter.Antialiasing)
        r = self.rect_image()
        target = round(r.width() * self.devicePixelRatioF())
        if target < self.img.width():
            if self.cached is None or self.cached.width() != target:
                self.cached = self.img.scaledToWidth(target, Qt.SmoothTransformation)
            painter.drawImage(r, self.cached)
        else:
            painter.drawImage(r, self.img)
        painter.translate(r.topLeft())
        painter.scale(r.width() / 2740, r.width() / 2740)
        painter.translate(1370, 1370)
        painter.rotate((self.index + 0.5) * 360 / self.days)
        painter.setPen(QPen(QColor(21, 46, 76, 145), 5, Qt.DashLine))
        painter.drawLine(0, -356, 0, -1220)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#172f4a"))
        painter.drawEllipse(QPointF(0, -1246), 13, 13)
        painter.end()


EN = {
    "日凌历 · 卫星网络日凌分布": "Solar Calendar · Satellite network",
    "卫星网络日凌历": "Solar Outage Calendar",
    "Walker Delta   /   全年分布": "Walker Delta   /   Annual view",
    "打开结果目录": "Open results",
    "计算参数": "Parameters",
    "恢复示例": "Reset example",
    "分析年份": "Year",
    "卫星总数 N": "Satellites N",
    "轨道面数 P": "Orbital planes P",
    "相位因子 F": "Phase factor F",
    "轨道高度 / km": "Altitude / km",
    "轨道倾角 / °": "Inclination / °",
    "初始升交点赤经 / °": "Initial RAAN / °",
    "日凌规避角 / °": "Avoidance angle / °",
    "每轨道周期窗口数": "Windows per orbit",
    "异轨连接策略": "Inter-plane strategy",
    "考虑 J2 摄动": "Include J2 perturbation",
    "计算日凌历": "Calculate calendar",
    "取消计算": "Cancel",
    "全年日凌历": "Annual calendar",
    "适应窗口": "Fit",
    "点选圆环查看日期   ·   滚轮缩放   ·   放大后拖动平移": "Select a day on the ring   ·   Scroll to zoom   ·   Drag to pan",
    "逐日查询": "Daily details",
    "当日同时中断峰值（条）": "Peak simultaneous outages",
    "导出当前结果": "Export results",
    "全年按 UTC 自然日统计": "Dates use UTC",
    "参数已更改，点击计算更新结果。": "Parameters changed. Calculate to update.",
    "参数与当前结果一致": "Parameters match the result.",
    "正在初始化…": "Starting…",
    "绘制日凌历…": "Drawing calendars…",
    "已取消计算。": "Calculation cancelled.",
    "计算完成，已保存至程序结果目录。": "Done. Results saved.",
    "计算失败，请检查参数。": "Calculation failed. Check parameters.",
    "保存结果": "Save results",
    "保存失败": "Save failed",
    "未能生成日凌历": "Calendar generation failed",
    "卫星总数 N 必须能被轨道面数 P 整除。": "N must be divisible by P.",
    "每个轨道面至少需要 3 颗卫星。": "At least 3 satellites per plane are required.",
    "相位因子 F 应满足 0 ≤ F < P。": "F must satisfy 0 ≤ F < P.",
    "结果文件不完整": "Incomplete output files",
    "计算进程退出，请检查运行环境或减小规模。": "Worker stopped. Check the environment or reduce the constellation size.",
    "连接策略无效。": "Invalid link strategy.",
    "SVG 文件渲染失败": "Cannot render SVG",
    "无法保存 PNG": "Cannot save PNG",
}


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("root")
        self.en = QLocale.system().language() != QLocale.Chinese
        self.setWindowTitle("日凌历 · 卫星网络日凌分布")
        self.resize(1270, 820)
        self.proc = None
        self.fields = {}
        self.folder = None
        self.cfg = {}
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 15, 20, 18)
        outer.setSpacing(14)
        top = row(outer)
        top.addWidget(label("卫星网络日凌历", "title"))
        top.addSpacing(8)
        top.addWidget(label("Walker Delta   /   全年分布", "hint"))
        top.addStretch()
        self.badge = label("", "teal")
        top.addWidget(self.badge)
        top.addSpacing(8)
        self.openbtn = button("打开结果目录", self.reveal)
        self.langbtn = button("English", self.switch_language, "light")
        top.addWidget(self.langbtn)
        top.addWidget(self.openbtn)
        body = row(outer)
        body.setSpacing(14)
        left = card(body, 294)
        center = card(body)
        right = card(body, 252)
        h = row(left)
        h.addWidget(label("计算参数", "head"))
        h.addStretch()
        self.reset = button("恢复示例", self.example, "light")
        h.addWidget(self.reset)
        form = QWidget()
        self.form = form
        grid = QGridLayout(form)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        self.limits = {}
        for i, (key, name, lo, hi) in enumerate(
            [
                ("year", "分析年份", 1900, 2100),
                ("N", "卫星总数 N", 9, 100000),
                ("P", "轨道面数 P", 3, 255),
                ("F", "相位因子 F", 0, 254),
                ("h", "轨道高度 / km", 100, 50000),
                ("inc", "轨道倾角 / °", 0, 180),
                ("raan0", "初始升交点赤经 / °", 0, 360),
                ("fov", "日凌规避角 / °", 0.001, 89.999),
                ("windows", "每轨道周期窗口数", 1, 128),
                ("strategy", "异轨连接策略", 0, 0),
            ]
        ):
            if key == "strategy":
                f = QComboBox()
                f.addItems(["MPDCS", "MEACS", "NSCS"])
                f.currentTextChanged.connect(self.changed)
            else:
                f = QLineEdit()
                f.setToolTip(f"{lo} – {hi}")
                f.textChanged.connect(self.changed)
                self.limits[key] = (name, lo, hi)
            f.setMinimumWidth(85)
            f.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            grid.addWidget(label(name), i, 0)
            grid.addWidget(f, i, 1)
            self.fields[key] = f
        self.j2 = QCheckBox("考虑 J2 摄动")
        self.j2.toggled.connect(self.changed)
        grid.addWidget(self.j2, grid.rowCount(), 0, 1, 2)
        left.addWidget(form)
        self.detail = label("", "hint", True)
        left.addWidget(self.detail)
        left.addStretch()
        self.status = label("", "hint", True)
        left.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        left.addWidget(self.progress)
        self.progress.hide()
        self.go = button("计算日凌历", self.start, "primary")
        left.addWidget(self.go)
        h = row(center)
        self.charttitle = label("全年日凌历", "head")
        h.addWidget(self.charttitle)
        h.addStretch()
        self.chart = Calendar()
        for t, k in [("−", 0.8), ("＋", 1.25), ("适应窗口", 0)]:
            b = button(t, lambda k=k: self.chart.scale(k))
            h.addWidget(b)
        center.addWidget(self.chart, 1)
        tip = label("点选圆环查看日期   ·   滚轮缩放   ·   放大后拖动平移", "hint")
        tip.setAlignment(Qt.AlignCenter)
        center.addWidget(tip)
        right.addWidget(label("逐日查询", "head"))
        h = row(right)
        self.date = QDateEdit()
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("yyyy-MM-dd")
        h.addWidget(button("‹", lambda: self.step(-1)))
        h.addWidget(self.date, 1)
        h.addWidget(button("›", lambda: self.step(1)))
        self.date.dateChanged.connect(self.query)
        self.chart.clicked.connect(self.pick)
        right.addWidget(label("当日同时中断峰值（条）", "teal"))
        self.peak = label("", "number")
        right.addWidget(self.peak)
        self.maxbtn = button("", self.show_max, "light")
        right.addWidget(self.maxbtn)
        rule(right)
        self.iname = label("", "blue")
        self.ename = label("", "red")
        self.intra = label("", "", True)
        self.inter = label("", "", True)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        box = QWidget()
        box.setStyleSheet("background:white")
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 6, 0)
        v.setSpacing(10)
        for t in (self.iname, self.intra, self.ename, self.inter):
            t.setTextInteractionFlags(Qt.TextSelectableByMouse)
            v.addWidget(t)
        v.addStretch()
        scroll.setWidget(box)
        right.addWidget(scroll, 1)
        rule(right)
        right.addWidget(label("导出当前结果", "head"))
        h = row(right)
        self.exports = []
        for ext in ("PNG", "SVG", "CSV"):
            b = button(ext, lambda k=ext: self.export(k))
            self.exports.append(b)
            h.addWidget(b)
        right.addWidget(label("全年按 UTC 自然日统计", "hint"))
        self.openbtn.setEnabled(False)
        for x in self.exports + [self.maxbtn, self.date]:
            x.setEnabled(False)
        self.translated = [
            (w, w.text())
            for w in self.findChildren(QWidget)
            if isinstance(w, (QLabel, QPushButton, QCheckBox))
            and w.text() in EN
            and w not in (self.go, self.charttitle)
        ]
        self.apply_language()
        self.example()

    def tr_ui(self, zh):
        return EN.get(zh, zh) if self.en else zh

    def switch_language(self):
        self.en = not self.en
        self.apply_language()
        if self.folder:
            img = QImage(str(self.folder / (self.image_stem() + ".png")))
            if not img.isNull():
                self.chart.img = img
                self.chart.cached = None
                self.chart.update()
            self.refresh_labels()
            self.query()
        if self.proc:
            self.progress_text(self.progress.value())
        else:
            self.changed()

    def apply_language(self):
        self.langbtn.setText("中文" if self.en else "English")
        self.setWindowTitle(self.tr_ui("日凌历 · 卫星网络日凌分布"))
        for widget, zh in self.translated:
            widget.setText(self.tr_ui(zh))
        self.go.setText(self.tr_ui("取消计算" if self.proc else "计算日凌历"))
        self.date.setLocale(QLocale("en_US" if self.en else "zh_CN"))
        self.date.calendarWidget().setLocale(self.date.locale())
        if not self.folder:
            self.charttitle.setText(self.tr_ui("全年日凌历"))

    def image_stem(self):
        return "solar_calendar" if self.en else BASE

    def refresh_labels(self):
        cfg = self.cfg
        self.charttitle.setText(
            f"{cfg['year']} Calendar" if self.en else f"{cfg['year']} 年日凌历"
        )
        state = (
            ("On" if self.en else "开") if cfg["j2"] else ("Off" if self.en else "关")
        )
        self.badge.setText(
            f"{cfg['N']}/{cfg['P']}/{cfg['F']}   ·   {cfg['strategy']}   ·   J2 {state}"
        )
        val = self.rows[self.maxidx]["同时中断链路数峰值"]
        self.maxbtn.setText(
            f"Annual peak   {val} links  →"
            if self.en
            else f"定位全年峰值   {val} 条  →"
        )

    def read(self):
        cfg = {}
        for key, (name, lo, hi) in self.limits.items():
            value = self.fields[key].text().strip()
            integer = key in ("N", "P", "F", "year", "windows")
            try:
                number = int(value) if integer else float(value)
            except ValueError:
                number = None
            if number is None or not lo <= number <= hi:
                if self.en:
                    kind = "an integer" if integer else "a number"
                    raise ValueError(f"{EN[name]} requires {kind} from {lo} to {hi}.")
                raise ValueError(
                    f"{name} 请填写 {lo} 至 {hi} 之间的"
                    + ("整数" if integer else "数值")
                )
            cfg[key] = number
        cfg["strategy"] = self.fields["strategy"].currentText()
        cfg["j2"] = self.j2.isChecked()
        validate(cfg)
        return cfg

    def notice(self, s, error=False):
        self.status.setText(self.tr_ui(s))
        self.status.setStyleSheet("color:" + ("#b43e27" if error else "#52718a"))

    def changed(self, *args):
        if self.proc:
            return
        try:
            cfg = self.read()
        except (ValueError, KeyError) as err:
            self.detail.setText("")
            self.notice(str(err), True)
            self.go.setEnabled(False)
            return
        self.go.setEnabled(True)
        self.detail.setText(
            f"{cfg['N'] // cfg['P']} per plane   ·   {cfg['N']:,} satellites"
            if self.en
            else f"每面 {cfg['N'] // cfg['P']} 颗卫星   ·   共 {cfg['N']:,} 颗"
        )
        self.notice(
            "参数已更改，点击计算更新结果。"
            if cfg != self.cfg
            else "参数与当前结果一致"
        )

    def example(self):
        self.j2.setChecked(DEFAULT["j2"])
        for k, f in self.fields.items():
            f.blockSignals(True)
            if k == "strategy":
                f.setCurrentText(DEFAULT[k])
            else:
                f.setText(str(DEFAULT[k]))
            f.blockSignals(False)
        self.changed()
        if self.folder and self.cfg == DEFAULT:
            self.pick(71)
        else:
            self.start()

    def load(self, folder, cfg, sample=False):
        with (folder / CSV).open(encoding="utf-8-sig") as file:
            rows = list(csv.DictReader(file))
        img = QImage(str(folder / (self.image_stem() + ".png")))
        if img.isNull() or not rows:
            raise ValueError("结果文件不完整")
        self.rows = rows
        self.folder = folder
        self.cfg = cfg
        self.chart.load(img, len(rows))
        self.startday = QDate(cfg["year"], 1, 1)
        self.date.blockSignals(True)
        self.date.setDateRange(self.startday, QDate(cfg["year"], 12, 31))
        self.date.blockSignals(False)
        self.maxidx = max(
            range(len(rows)), key=lambda i: int(rows[i]["同时中断链路数峰值"])
        )
        self.refresh_labels()
        for x in self.exports + [self.openbtn, self.maxbtn, self.date]:
            x.setEnabled(True)
        self.pick(71 if sample else self.maxidx)

    def pick(self, index):
        if self.folder:
            self.date.setDate(self.startday.addDays(index))
            self.query()

    def show_max(self):
        self.chart.scale(0)
        self.pick(self.maxidx)

    def step(self, delta):
        if self.folder:
            self.pick((self.chart.index + delta) % len(self.rows))

    def query(self, *args):
        if not self.folder:
            return
        i = self.startday.daysTo(self.date.date())
        self.chart.index = i
        self.chart.update()
        r = self.rows[i]
        p = self.cfg["P"]
        self.peak.setText(r["同时中断链路数峰值"])
        if self.en:
            self.iname.setText(
                f"Intra-plane · {r['同轨面数']} plane"
                + ("" if r["同轨面数"] == "1" else "s")
            )
            self.intra.setText(", ".join(r["同轨编号"].split()) or "None")
            self.ename.setText(
                f"Inter-plane · {r['异轨面对数']} pair"
                + ("" if r["异轨面对数"] == "1" else "s")
            )
            self.inter.setText(
                "   ".join(f"{m}-{int(m) % p + 1}" for m in r["异轨编号"].split())
                or "None"
            )
            return
        self.iname.setText("同轨中断  ·  " + r["同轨面数"] + " 个轨道面")
        self.intra.setText("、".join(r["同轨编号"].split()) or "无")
        self.ename.setText("异轨中断  ·  " + r["异轨面对数"] + " 对轨道面")
        self.inter.setText(
            "   ".join(f"{m}-{int(m) % p + 1}" for m in r["异轨编号"].split()) or "无"
        )

    def reveal(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder)))

    def export(self, ext):
        source = self.folder / (
            ("daily_planes.csv" if self.en else CSV)
            if ext == "CSV"
            else self.image_stem() + "." + ext.lower()
        )
        name = source.stem
        c = self.cfg
        stem = f"{name}_{c['year']}_{c['N']}-{c['P']}-{c['F']}_{c['strategy']}"
        stem += "_J2-on" if c["j2"] else "_J2-off"
        dest, _ = QFileDialog.getSaveFileName(
            self,
            self.tr_ui("保存结果"),
            str(Path.home() / "Downloads" / (stem + source.suffix)),
            f"{ext} (*{source.suffix})",
        )
        if not dest:
            return
        if not dest.lower().endswith(source.suffix):
            dest += source.suffix
        try:
            if source.resolve() != Path(dest).resolve():
                shutil.copyfile(source, dest)
        except OSError as err:
            QMessageBox.warning(self, self.tr_ui("保存失败"), str(err))

    def start(self):
        if self.proc:
            self.cancel = True
            self.proc.kill()
            return
        try:
            self.pending = self.read()
            self.temp = tempfile.TemporaryDirectory(prefix="solar-")
        except (ValueError, OSError) as err:
            self.notice(str(err), True)
            return
        self.cancel = False
        self.form.setEnabled(False)
        self.reset.setEnabled(False)
        self.go.setText(self.tr_ui("取消计算"))
        self.progress.setValue(0)
        self.progress.show()
        self.notice("正在初始化…")
        proc = QProcess(self)
        self.proc = proc
        proc.readyReadStandardOutput.connect(self.report)
        proc.finished.connect(self.done)
        proc.errorOccurred.connect(self.process_error)
        proc.start(
            sys.executable,
            [
                "-u",
                "-X",
                "utf8",
                str(Path(__file__).resolve()),
                "--worker",
                json.dumps(self.pending),
                self.temp.name,
            ],
        )

    def process_error(self, error):
        if error == QProcess.FailedToStart:
            self.done(-1)

    def report(self):
        while self.proc and self.proc.canReadLine():
            s = bytes(self.proc.readLine()).decode().strip()
            if s.isdigit():
                self.progress.setValue(int(s))
                self.progress_text(int(s))

    def progress_text(self, value):
        if value >= 96:
            self.notice("绘制日凌历…")
        elif value > 0:
            self.notice(
                f"Calculating   {value}%"
                if self.en
                else f"正在计算全年日凌分布   {value}%"
            )
        else:
            self.notice("正在初始化…")

    def done(self, code, *args):
        proc = self.proc
        if not proc:
            return
        self.proc = None
        try:
            if self.cancel:
                self.notice("已取消计算。")
                return
            if code:
                msg = (
                    bytes(proc.readAllStandardError()).decode(errors="replace").strip()
                )
                raise ValueError(
                    msg.splitlines()[-1]
                    if msg
                    else "计算进程退出，请检查运行环境或减小规模。"
                )
            c = self.pending
            path = output_dir() / (
                datetime.now().strftime("%Y%m%d-%H%M%S-%f")
                + f"_{c['year']}_{c['N']}-{c['P']}-{c['F']}_{c['strategy']}"
            )
            path = path.with_name(path.name + ("_J2-on" if c["j2"] else "_J2-off"))
            shutil.copytree(self.temp.name, path)
            self.load(path, c, c == DEFAULT)
            self.notice("计算完成，已保存至程序结果目录。")
        except Exception as err:
            self.notice("计算失败，请检查参数。", True)
            QMessageBox.warning(
                self, self.tr_ui("未能生成日凌历"), self.tr_ui(str(err))
            )
        finally:
            proc.deleteLater()
            self.temp.cleanup()
            self.form.setEnabled(True)
            self.reset.setEnabled(True)
            self.progress.hide()
            self.go.setText(self.tr_ui("计算日凌历"))

    def closeEvent(self, event):
        if self.proc:
            self.cancel = True
            self.proc.kill()
            self.proc.waitForFinished(3000)
        event.accept()


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--worker":
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        worker_app = QApplication([sys.argv[0]])
        compute(
            json.loads(sys.argv[2]), Path(sys.argv[3]), lambda n: print(n, flush=True)
        )
        sys.exit(0)
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    app.setApplicationName("Solar Calendar")
    win = Window()
    size = app.primaryScreen().availableGeometry()
    win.resize(min(1270, size.width() - 28), min(820, size.height() - 50))
    win.show()
    win.raise_()
    win.activateWindow()
    sys.exit(app.exec())
