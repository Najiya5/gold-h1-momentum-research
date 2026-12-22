# -*- coding: utf-8 -*-
"""黄金 H1 动量策略 —— 满仓版回测

“满仓”定义：
  - 每次开仓，用当时已实现权益（初始 100 万 + 已平仓盈亏）的 100% 作为名义本金，
    按当根 H1 收盘价 1 倍名义（不加杠杆）开多/开空，手数向下取 0.01 手；
    lots = floor(权益 / (price * 100) / 0.01) * 0.01
  - 不使用“总分析师”的 1 / 0.5 / 0 仓位折扣（满仓就是始终全额）
  - 其余风控照旧：D1 PSAR 方向过滤、ATRP 闸门（>1.4×均线拦开仓）、越线减半一次、
    1.5×ATR 止损（含 0.05 滑点）、信号消失收盘平仓
  - 成本照旧：点差 0.08/盎司（1 手=100 盎司，$8/手），无佣金

对照：另算一个“满仓 × 总分析师折扣”的变体（够不够满仓就给看）。
"""
import os
import sys
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(ROOT, "data")
RESULTS = os.path.join(ROOT, "results")
os.makedirs(DATA, exist_ok=True)
os.makedirs(RESULTS, exist_ok=True)
sys.path.insert(0, os.path.join(HERE, "indicators"))
from indicator import osma
from vol_event_layer import atrp
from psar import psar_frame, align_trend
from daily_analyst import compute_daily_state

CONTRACT = 100.0
E0 = 1_000_000.0
STOP_ATR = 1.5
FACTOR = 1.4
CUT = 0.5
SPREAD = 0.08
SLIP = 0.05


def run_fullpos(ind, allow_long, allow_short, dcoef=None):
    """满仓版。dcoef=None → 纯满仓；给 dcoef → 满仓 × 总分析师折扣。"""
    o = ind["osma"].to_numpy(); s = ind["signal"].to_numpy()
    price = ind["close"].to_numpy(); high = ind["high"].to_numpy(); low = ind["low"].to_numpy()
    atr_v = ind["atr"].to_numpy(); atrp_v = ind["atrp"].to_numpy(); atrp_ma = ind["atrp_ma"].to_numpy()
    idx = ind.index
    gate = atrp_v > atrp_ma * FACTOR
    dcoef = np.ones(len(ind)) if dcoef is None else np.asarray(dcoef, dtype=float)
    allow_long = np.asarray(allow_long, dtype=bool)
    allow_short = np.asarray(allow_short, dtype=bool)
    cost_acc = [0.0]; slip_acc = [0.0]

    def cost_of(l):
        cost_acc[0] += SPREAD * l * CONTRACT
        return SPREAD * l * CONTRACT

    pos = 0; lots = 0.0; ep = 0.0; ei = 0; cut_done = False
    cur = []; trades = []; equity = 0.0
    curve = np.zeros(len(ind))
    in_mkt = np.zeros(len(ind), dtype=bool)
    exp_ratio = np.zeros(len(ind))
    n_block_psar = n_block_gate = n_cut = n_stop = n_block_other = 0

    for i in range(len(ind)):
        p = price[i]; stopped = False
        if pos == 1:
            stop = ep - atr_v[ei] * STOP_ATR
            if low[i] <= stop:
                fill = stop - SLIP
                slip_acc[0] += SLIP * lots * CONTRACT
                cur.append((fill - ep) * lots * CONTRACT - cost_of(lots))
                trades.append(sum(cur)); equity += trades[-1]; cur = []; pos = 0
                stopped = True; n_stop += 1
        elif pos == -1:
            stop = ep + atr_v[ei] * STOP_ATR
            if high[i] >= stop:
                fill = stop + SLIP
                slip_acc[0] += SLIP * lots * CONTRACT
                cur.append((ep - fill) * lots * CONTRACT - cost_of(lots))
                trades.append(sum(cur)); equity += trades[-1]; cur = []; pos = 0
                stopped = True; n_stop += 1

        if not stopped:
            if pos != 0 and gate[i] and not cut_done:
                c = round(lots * CUT / 0.01) * 0.01
                if c > 0:
                    cur.append(((p - ep) if pos == 1 else (ep - p)) * c * CONTRACT - cost_of(c))
                    lots = round((lots - c) / 0.01) * 0.01
                    cut_done = True; n_cut += 1
                    if lots < 0.01:
                        trades.append(sum(cur)); equity += trades[-1]; cur = []; pos = 0

            if pos == 1 and not (o[i] > 0 and s[i] > 0):
                cur.append((p - ep) * lots * CONTRACT - cost_of(lots))
                trades.append(sum(cur)); equity += trades[-1]; cur = []; pos = 0
            elif pos == -1 and not (o[i] < 0 and s[i] < 0):
                cur.append((ep - p) * lots * CONTRACT - cost_of(lots))
                trades.append(sum(cur)); equity += trades[-1]; cur = []; pos = 0

            if pos == 0 and ((o[i] > 0 and s[i] > 0) or (o[i] < 0 and s[i] < 0)):
                want_long = (o[i] > 0 and s[i] > 0)
                if gate[i]:
                    n_block_gate += 1
                elif want_long and not allow_long[i]:
                    n_block_psar += 1
                elif (not want_long) and not allow_short[i]:
                    n_block_psar += 1
                else:
                    ev = E0 + equity
                    l = np.floor(ev / (p * CONTRACT) * dcoef[i] / 0.01) * 0.01
                    if l < 0.01:
                        n_block_other += 1
                    else:
                        pos = 1 if want_long else -1
                        ep = p; ei = i; lots = l; cut_done = False; cur = []

        if pos == 1:
            curve[i] = equity + (p - ep) * lots * CONTRACT
        elif pos == -1:
            curve[i] = equity + (ep - p) * lots * CONTRACT
        else:
            curve[i] = equity
        if pos != 0:
            in_mkt[i] = True
            exp_ratio[i] = lots * CONTRACT * price[i] / max(E0 + curve[i], 1.0)


    eqv = pd.Series(curve + E0, index=idx)  # 账户权益（美元）
    tr = np.array(trades)
    w = tr[tr > 0]; l_ = tr[tr < 0]
    peak = eqv.cummax()
    dd = eqv / peak - 1.0
    days = max((idx[-1] - idx[0]).days, 1)
    daily = eqv.resample("1D").last().dropna()
    dret = daily.pct_change().dropna()
    sharpe = (dret.mean() / dret.std() * np.sqrt(252)) if len(dret) > 2 and dret.std() > 0 else 0.0
    ret = eqv.iloc[-1] / E0 * 100 - 100
    ann_v = ((eqv.iloc[-1] / E0) ** (365 / days) - 1) * 100
    return dict(n=len(tr), ret=ret, mdd=float(dd.min() * 100),
                ann=ann_v,
                calmar=(ann_v / abs(float(dd.min() * 100))) if dd.min() < 0 else np.nan,
                sharpe=sharpe, win=(tr > 0).mean() * 100,
                pf=(w.sum() / -l_.sum()) if len(l_) and l_.sum() < 0 else np.inf,
                avg=tr.mean(), days=days,
                cost=float(cost_acc[0]), slip=float(slip_acc[0]),
                time_in=float(in_mkt.mean() * 100),
                exp_avg=float(exp_ratio[in_mkt].mean()) if in_mkt.any() else 0.0,
                exp_avg_all=float(exp_ratio.mean()),
                n_block_psar=n_block_psar, n_block_gate=n_block_gate, n_block_other=n_block_other,
                n_cut=n_cut, n_stop=n_stop, eqv=eqv, dd=dd, trades=tr)


def max_drawdown_period(eqv):
    """返回最大回撤：峰、谷、回前高，天数。"""
    peak_val = eqv.cummax()
    dd = eqv / peak_val - 1.0
    trough_t = dd.idxmin()
    # peak before trough
    before = eqv.loc[:trough_t]
    peak_t = before.idxmax()
    peak_v = eqv.loc[peak_t]
    # recovery: first after trough with value >= peak_v
    after = eqv.loc[trough_t:]
    rec = after[after >= peak_v]
    rec_t = rec.index[0] if len(rec) else None
    return dict(peak_t=peak_t, trough_t=trough_t, rec_t=rec_t, peak_v=float(peak_v),
                trough_v=float(eqv.loc[trough_t]), dd=float(dd.loc[trough_t] * 100),
                to_trough=(trough_t - peak_t).days,
                to_rec=(rec_t - trough_t).days if rec_t is not None else None,
                total=(rec_t - peak_t).days if rec_t is not None else None)


def yearly(eqv):
    ye = eqv.resample("YE").last()
    out = {}
    prev = eqv.iloc[0]
    for t, v in ye.items():
        if t.year == 2009:
            out[t.year] = (v / eqv.iloc[0] - 1) * 100
        else:
            out[t.year] = (v / prev - 1) * 100
        prev = v
    return out


def main():
    h = pd.read_csv(os.path.join(DATA,  "XAUUSD_H1_histdata_2009_2025.csv"), parse_dates=["time"]).set_index("time")
    h.index = h.index + pd.Timedelta(hours=15)
    d1 = pd.read_csv(os.path.join(DATA,  "XAUUSD_D1_fromH1_histdata.csv"), parse_dates=["time"]).set_index("time")
    vix = pd.read_csv(os.path.join(DATA,  "VIX_daily_yahoo.csv"), index_col=0, parse_dates=True)["vix"]
    vix.index = vix.index + pd.Timedelta(hours=8)

    state = compute_daily_state(d1, lookback=250, vol_window=20, atr_window=14, vix=vix)
    dc = state["coeff"].copy(); dc.index = dc.index + pd.Timedelta(days=1)
    dcoef = dc.reindex(h.index, method="ffill").fillna(1.0).to_numpy()

    d1p = psar_frame(d1); sar = align_trend(d1p, h.index, "psar_trend")
    up = (sar == 1); dn = (sar == -1)

    ind = atrp(h, 3, 10).join(osma(h, 5, 20, 30), how="inner", rsuffix="_o")
    ind = ind.dropna(subset=["atrp", "atrp_ma", "osma", "signal"])
    al = up.reindex(ind.index).fillna(False); ad = dn.reindex(ind.index).fillna(False)
    dc = pd.Series(dcoef, index=h.index).reindex(ind.index).fillna(1.0)

    r = run_fullpos(ind, al, ad, None)
    r2 = run_fullpos(ind, al, ad, dc)

    # 零成本对照（只看成本影响）
    _sp0, _sl0 = SPREAD, SLIP
    globals()["SPREAD"] = 0.0; globals()["SLIP"] = 0.0
    r2g = run_fullpos(ind, al, ad, dc)
    globals()["SPREAD"] = _sp0; globals()["SLIP"] = _sl0
    print("\n零成本 满仓+总分析师: 总收益 %.2f%% | 年化 %.2f%% | 最大回撤 %.2f%% | 夏普 %.2f | PF %.2f" % (
        r2g["ret"], r2g["ann"], r2g["mdd"], r2g["sharpe"], r2g["pf"]))

    for tag, rr in [("满仓（纯满仓，不用总分析师）", r), ("满仓 × 总分析师折扣", r2)]:
        print("\n====", tag, "====")
        print("%d 笔 | 总收益 %.2f%% | 年化 %.2f%% | 最大回撤 %.2f%% | 夏普 %.2f | PF %.2f | 胜率 %.1f%% | 平均 %s" % (
            rr["n"], rr["ret"], rr["ann"], rr["mdd"], rr["sharpe"], rr["pf"], rr["win"], round(rr["avg"], 1)))
        print("cut", rr["n_cut"], "stop", rr["n_stop"], "psar block", rr["n_block_psar"], "gate block", rr["n_block_gate"])
        print("cost spread $%.0f | slippage $%.0f | total $%.0f (%.2f pp of initial)" % (
            rr["cost"], rr["slip"], rr["cost"] + rr["slip"], (rr["cost"] + rr["slip"]) / E0 * 100))
        print("time in market %.1f%% | avg notional exposure when in %.1f%% of equity | all-sample avg %.1f%%" % (
            rr["time_in"], rr["exp_avg"] * 100, rr["exp_avg_all"] * 100))
        md = max_drawdown_period(rr["eqv"])
        print("maxdd period", md)
        print("yearly:", {k: round(v, 2) for k, v in yearly(rr["eqv"]).items()})

    r["eqv"].to_csv(os.path.join(RESULTS, "XAUUSD_H1_fullpos_equity.csv"), index_label="time", header=["equity"])
    r2["eqv"].to_csv(os.path.join(RESULTS, "XAUUSD_H1_fullpos_dcoef_equity.csv"), index_label="time", header=["equity"])
    pd.DataFrame({"trade": r["trades"]}).to_csv(os.path.join(RESULTS, "XAUUSD_H1_fullpos_trades.csv"), index=False)
    pd.DataFrame({"trade": r2["trades"]}).to_csv(os.path.join(RESULTS, "XAUUSD_H1_fullpos_dcoef_trades.csv"), index=False)

    # save summary json
    import json
    summ = {k: (float(v) if isinstance(v, (np.floating, np.integer)) else v) for k, v in r.items() if k not in ("eqv", "dd", "trades")}
    md = max_drawdown_period(r["eqv"])
    summ["mdd_period"] = {k: (str(v) if hasattr(v, "strftime") else v) for k, v in md.items()}
    summ["yearly"] = {int(k): float(v) for k, v in yearly(r["eqv"]).items()}
    with open(os.path.join(RESULTS, "gold_fullpos_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summ, f, ensure_ascii=False, indent=1, default=str)
    print("\nsaved")


if __name__ == "__main__":
    main()
