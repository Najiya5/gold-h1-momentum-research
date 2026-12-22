# -*- coding: utf-8 -*-
"""Parabolic SAR（Wilder 原始算法）

参数用 MT4 默认：step 0.02，maximum 0.2

方向定义：
  点（SAR）在 K 线下方 → 向上趋势
  点（SAR）在 K 线上方 → 向下趋势

算法（Wilder 1978）：
  sar(t) = sar(t-1) + af × (ep - sar(t-1))
    ep = 极值点（上升趋势取最高价，下降趋势取最低价）
    af = 加速因子，从 step 起，每创新极值 +step，上限 maximum
  约束：上升趋势中 sar 不得高于前两根的最低价；下降趋势中不得低于前两根的最高价
  反转：上升趋势中最低价跌破 sar → 转下降，sar 重置为 ep，af 重置为 step
"""

import numpy as np
import pandas as pd


def psar(high, low, af_step=0.02, af_max=0.2):
    """返回 (sar, trend)；trend = 1 向上，-1 向下"""
    high = np.asarray(high, dtype=float)
    low = np.asarray(low, dtype=float)
    n = len(high)
    if n < 3:
        return np.full(n, np.nan), np.zeros(n, dtype=int)

    sar = np.full(n, np.nan)
    trend = np.zeros(n, dtype=int)

    # 初始方向：用前两根比较
    up = high[1] >= high[0]
    ep = high[0] if up else low[0]
    af = af_step
    sar[0] = low[0] if up else high[0]
    sar[1] = sar[0]
    trend[0] = trend[1] = 1 if up else -1

    for i in range(2, n):
        # 先按当前趋势推进
        cand = sar[i - 1] + af * (ep - sar[i - 1])

        if up:
            # 不得高于前两根最低价
            cand = min(cand, low[i - 1], low[i - 2])
            if low[i] < cand:
                # 反转
                up = False
                sar[i] = ep
                ep = low[i]
                af = af_step
            else:
                sar[i] = cand
                if high[i] > ep:
                    ep = high[i]
                    af = min(af + af_step, af_max)
        else:
            cand = max(cand, high[i - 1], high[i - 2])
            if high[i] > cand:
                up = True
                sar[i] = ep
                ep = high[i]
                af = af_step
            else:
                sar[i] = cand
                if low[i] < ep:
                    ep = low[i]
                    af = min(af + af_step, af_max)

        trend[i] = 1 if up else -1

    return sar, trend


def psar_frame(df, af_step=0.02, af_max=0.2):
    """给 DataFrame 加上 psar / psar_trend 两列"""
    s, t = psar(df["high"], df["low"], af_step, af_max)
    out = df.copy()
    out["psar"] = s
    out["psar_trend"] = t
    return out


def align_trend(df_src, idx_target, col="psar_trend"):
    """把高周期趋势对齐到低周期时间轴

    ★ 只用「已收盘」的高周期 K 线：
      先 shift(1)，再 ffill 到目标时间轴，避免用未来数据
    """
    s = df_src[col].shift(1)
    # 高周期 K 线时间戳是「开始时间」，用最后已知收盘值即可
    s = s.reindex(idx_target, method="ffill")
    return s
