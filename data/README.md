# 数据说明

原始行情数据**不随本仓库分发**（HistData.com 与 Tickmill 的数据各自受其许可条款约束）。要复现回测，请自备下面的文件并放进 `data/` 目录（csv，含表头）。

| 文件名 | 内容 | 区间 |
|---|---|---|
| `XAUUSD_H1_histdata_2009_2025.csv` | XAU/USD H1（HistData） | 2009-03-16 → 2025-12-31（对齐后 99,945 根） |
| `XAUUSD_H1_histdata_2009_2026_07.csv` | 上表 + Tickmill 延伸（已拼接） | 2009-03-16 → 2026-07-04（102,918 根） |
| `XAUUSD_D1_fromH1_histdata.csv` | XAU/USD D1（由 H1 按 08:00 边界重采样） | 2009-03-16 → 2025-12-31 |
| `XAUUSD_D1_histdata_2009_2026_07.csv` | 上表 + Tickmill D1 延伸（已拼接） | 2009-03-16 → 2026-07-03 |
| `VIX_daily_yahoo.csv` | VIX 日线（列名 `vix`） | 1999-12 → 2026-12-18 |

## 字段

`time, open, high, low, close, volume`（`VIX_daily_yahoo.csv` 为 `date,vix`；日期列可被 pandas 解析）。

## 对齐（复现关键）

- HistData 的 H1 时间戳 **+15 小时** 才对齐经纪商（Tickmill）时间；
- VIX 日线索引 **+8 小时**，对齐 D1 的 08:00 时间戳；
- 总分析师取**昨日**的系数（D1 state 的 index +1 天后 ffill 到 H1）；
- 2026 延伸：HistData 到 2026-01-01 07:00，Tickmill 从 2026-01-02 09:00 接上（元旦休市）。重叠段 4,129 根，收盘相关 0.999982，平均价差 −$0.31，未做价格平移。

## 来源

- HistData.com：XAUUSD H1（2009–2025）
- Tickmill MT5 的 XAUUSD H1 / D1（2026 延伸，`XAUUSD_H1_Tickmill-DemoUK.csv` 等导出）
- Yahoo Finance：VIX（`^VIX`）日线

> 重新分发受许可限制，请只在本机使用，不要把这些 CSV 再上传到公开仓库。
