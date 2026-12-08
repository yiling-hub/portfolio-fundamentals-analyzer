# Custom Portfolio · Portfolio-Level Fundamental Analysis

Look-through fundamentals for a user-built stock basket (a Custom Portfolio / ETF-like Basket, not a legally issued ETF): portfolio P/E, P/B, ROE and Debt-to-Equity, plus the look-through earnings attributable to every 1,000 invested.

```bash
pip install -r requirements.txt
streamlit run app.py                    # live data from Yahoo Finance by default (free, no API key)
python -m pytest -q                     # run the 26 tests
python inspect_yahoo.py AAPL JPM TSM    # check the fields Yahoo returns
FINNHUB_API_KEY=xxx python inspect_finnhub.py AAPL JPM TSM   # check Finnhub fields before using live data
```

## 计算方法

组合价值为 V、在公司 i（市值 MC_i）上的权重为 w_i 时，组合持有该公司 w_i·V / MC_i 的比例。因此任意财务金额 X_i 的穿透份额为 V·w_i·X_i / MC_i。每家公司先转换成三个**无单位、可加总**的量：

| 内部量 | 定义 | 首选来源 → 备选来源 |
|---|---|---|
| E/P（盈利收益率） | 净利润 / 市值 | 原始金额 → 1 / 供应商 P/E → 供应商 ROE × B/M |
| B/M（账面市值比） | 股东权益 / 市值 | 原始金额 → 1 / 供应商 P/B |
| D/M（债务市值比） | 总债务 / 市值 | 原始金额 → 供应商 D/E × B/M |

| 组合指标 | 公式 | 含义 |
|---|---|---|
| Portfolio P/E | 1 / Σ(w·E/P) | 穿透市值 / 穿透盈利 |
| Portfolio P/B | 1 / Σ(w·B/M) | 穿透市值 / 穿透权益 |
| Portfolio ROE | Σ(w·E/P) / Σ(w·B/M) | 穿透净利润 / 穿透权益（与 Σ(w·ROE/PB)/Σ(w/PB) 等价） |
| Portfolio D/E | Σ(w·D/M) / Σ(w·B/M) | 穿透总债务 / 穿透权益 |
| Earnings per 1,000 invested | 1000 · Σ(w·E/P) | 盈利暴露估算，**不是 EPS** |

以上都不是成分股比率的算术加权平均。测试中有手算的两股票例子：正确的组合 P/E 是 28.6x，简单加权平均得到的 35x 是错的。

**Portfolio EPS 不计算**：EPS 是"每股"指标，各公司股数不同，自建篮子本身也没有股数，所以界面显示"Not directly comparable"并给出解释。

## 相对原需求文档的修改

1. **亏损股不剔除。** 内部存 E/P 而不是 P/E：亏损公司的 E/P 为负，可以照常加总。剔除亏损股会高估组合盈利、低估 P/E。只有穿透盈利合计 ≤ 0 时，组合 P/E 才显示 Not meaningful。B/M 同理：账面权益为负的公司保留在汇总里。
2. **部分覆盖的规则写明。** 缺数据的持仓先剔除，剩余权重再归一化，结果标为 PARTIAL，并提示"假设被剔除持仓与已覆盖持仓相似"。
3. **覆盖率阈值定为 80%**（侧边栏可调）。低于阈值时不显示组合数值。
4. **金融股不参与 D/E。** 银行、保险的债务属于经营资金，混入会严重扭曲组合 D/E。覆盖率按非金融持仓计算；侧边栏可以关闭这一规则。P/E、P/B、ROE 照常包含金融股。
5. **币种规则按数据类型区分。** 比率无单位，不需要统一币种。原始金额只在"财报币种 = 市值币种"时使用。像 ADR（例如 TSM：财报用新台币、市值用美元）这种情况会自动改用供应商比率，并给出警告。
6. **权重不含现金**，界面上有说明。

其他规则：
- 财报期间比篮子中最新的期间早 200 天以上，或者缺少期间，该持仓排除。
- P/E 绝对值超过 1000、P/B 超过 100 视为异常值：给出警告，但不剔除。
- 每个结果都带 value、status（valid / partial / unavailable / not_meaningful）、coverage_weight、methodology、reporting_period、currency、source、updated_at（取覆盖持仓中最旧的数据时间）、warnings、被排除持仓及原因，以及各持仓对分子的贡献占比（用于溯源）。

## 目录

```
portfolio/
  fundamentals_models.py      # ConstituentFundamentals, MetricResult, Holding, WeightBasis ...
  fundamentals_validation.py  # 期间、币种、异常值检查；推导 E/P、B/M、D/M
  fundamentals_aggregator.py  # calculate_portfolio_pe/pb/roe/debt_to_equity, earnings_per_1000, coverage
  weights.py                  # current_weights / target_weights（不混用）
data/
  fundamentals.py             # Finnhub 请求 + 12 小时磁盘缓存
  fundamentals_normalizer.py  # Finnhub 字段 → 内部模型（含单位换算）
  sample_data.py              # Demo 合成数据（虚构公司）
dashboard/
  portfolio_fundamentals.py   # 组合指标卡片 + EPS 说明卡
  fundamentals_view.py        # 成分股明细表
app.py                        # Streamlit 入口
inspect_finnhub.py            # 打印 Finnhub 原始返回，用来核对字段映射
tests/
```

## 数据源

侧边栏可以选三种数据源：

- **Yahoo Finance (live)**，默认：通过 yfinance 获取，免费、不用注册。会拿到股价、市值、P/E、P/B、ROE、D/E、EPS，以及最近 4 个季度的净利润、最新的股东权益和总债务。有原始金额时优先按原始金额计算，结果更准。
  - yfinance 不是 Yahoo 官方接口，字段可能变化，频繁请求也可能被限流。数据缓存 5 分钟，侧边栏有 Refresh 按钮。
  - 单位已经换算：Yahoo 的 `debtToEquity` 是百分比（150 表示 1.5x），`returnOnEquity` 是小数。
- **Finnhub (live)**：需要 API key，见下一节。
- **Demo (synthetic)**：虚构公司和数据，用来查看各种特殊情况的处理效果。

## 接入 Finnhub 前必须核对

`data/fundamentals_normalizer.py` 里的字段名和单位是按 Finnhub 公开文档写的，**还没有用真实账户的返回验证过**：

- `marketCapitalization` 的单位是百万；
- `roeTTM` 是百分比（150 表示 150%）；
- `totalDebt/totalEquityQuarterly` 是普通比率；
- 报告期取自 `series.quarterly`。

请先运行 `inspect_finnhub.py`，对照实际输出调整 `FINNHUB_FIELD_MAP`。Finnhub 的 metric 接口只提供比率，不提供原始净利润和权益，所以在 Finnhub 模式下走的是比率推导路径。取不到的字段一律保持为空，不会被编造或替代。

## 接入现有的 Stock Basket Portfolio Simulator

- `portfolio/` 下的模块不依赖 Streamlit，可以直接复制过去。
- 把你现有的持仓转换成 `Holding(ticker, shares, price, target_weight)`，然后调用 `analyze_portfolio(...)` 和 `constituent_rows(...)`。
- Dashboard 中调用 `render_portfolio_fundamentals(results)` 和 `render_constituents(rows)`。
