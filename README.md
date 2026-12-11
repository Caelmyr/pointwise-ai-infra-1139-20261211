# GlazeWash 釉雾底版工坊

## 本机运行（Python 3.11 标准库）

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_*.py'
./run --room work/demo demo
./run --room work/fault fault-replay
./run --room work/bench bench --count 20

# 全带校准 + 合印挂起 + 重启续印的端到端验收（60 个单测 + 47 项实跑核对）
./scripts/verify.sh
# 只跑真实 CLI/HTTP 场景驱动（产物与报告在 work/gsb-verify/）
python3 -B scripts/verify_gsb.py
```

日常演练用独立版房与印台账本验证样张、签单、实际压印耗料和回执。故障回放核对包含已印窗的请求和后续合法印刷。基准统计实际完成窗、吞吐量、批次时延与 Python 峰值内存。

## 从底版复核到印台

```sh
./run --room work/proof form examples/form.json
./run --room work/proof receive celadon examples/east.json
./run --room work/proof receive celadon examples/west.json
./run --room work/proof audit celadon
./run --room work/proof issue celadon separate
./run --room work/proof export celadon work/permit.json
./run --room work/press install work/permit.json
./run --room work/press mount examples/mount.json
./run --room work/press print examples/print.json
./run --room work/press serve --port 23252
```

`GET /routes` 列出入口，`POST /print` 和 `POST /shim` 使用对应 JSON 示例。`GET /meter/celadon/right` 读印台实际容差，`GET /receipt/celadon/first` 读原回执。

[数据契约](docs/SPEC.md)和[工程结构](docs/DESIGN.md)记录读数来源、纸窗、垫片与历史。

## 全闭容差带磨耗校准与同版合印（GSB 值班场景）

旧报告只扫容差带两端，会漏掉带内峰值。现在 `audit` 对每条闭带 `[lo,hi]`
用有理数精确求两版**平均磨耗差** `D(T)=mean_wear_trial(T)-mean_wear_standard(T)`
在整段闭带上的最大值：候选点包含带端点、两版全部登记厚度断点，以及每段二次
曲线的有理顶点；零磨耗片始终在 `n` 分母中。审计输出 `worst_tolerance`、
`worst_difference`、`lo_difference`、`hi_difference` 与全部临界 `points`，
`eligible` 仅当全带 `worst_difference<=0`。同一批证据重排、重切分页或重送
不改变证据封印与签发结果（遮挡行不计值、同最高修订冲突待补、共用条带判废等
规则不变）。

对照夹具（旧版 `[1,1,1,1,1,6]`、候选 `[0,0,0,0,4,5]`、带 `[0,1]`）：

| 容差 T | 0 | **1/2** | 1 |
| --- | --- | --- | --- |
| 平均磨耗差 D(T) | 0 | **+1/6** | 0 |

两端一致为 0，但中间 `T=1/2` 候选版平均磨耗反而高 `1/6`，故该带**不获准**，
`separate` 许可 `approved=[]`，容差 `3/4` 的单窗实压由印台独立回落旧版
`standard`：各工位擦除 `[1/4×5, 21/4]`，`removed=13/2`、`wear=223/8`
（候选版仅作 `preview` 对照：`15/2`、`229/8`）。

第二组夹具（旧版 `[0,0,4,4,5]`、候选 `[2,2,2,3,6]`、带 `[1,2]` 与 `[4,5]`，
两窗工作容差 `2` 与 `4`）的判定：

- 带 `[1,2]`：全带 `D<=0`，最差 `D=0` @ `T=2` → **获准**；容差 2 的窗采用候选版。
- 带 `[4,5]`：最差 `D=3/5` @ `T=4`（`T=5` 时仍有 `1/5`）→ **不获准**；容差 4 的窗沿用旧版。

两种工作方式都由 `scripts/verify_gsb.py` 走真实 CLI / HTTP 印台并由印台 SQLite
独立记账（报告 `work/gsb-verify/verify-report.json`，47 项核对）：

| 方式 | 底版 | 压印次数 | 印台记录擦除总量 | 磨耗平方和 |
| --- | --- | --- | --- | --- |
| **A 按带分窗（本班实际采用）**：`separate` 许可，低窗 tol2→trial、高窗 tol4→standard，分两次请求 | 两版各一窗 | **2** | **6**（trial 5 + standard 1） | 18（17+1） |
| B 整张保守旧版一次合印（`uniform` 许可在 b2 不全获准时空获准集，全纸回落 standard） | 全旧版 | **1** | **8**（低窗 7 + 高窗 1） | 18（17+1） |

方式 B 省 1 次压印，但同一份纸样上多耗 `2` 个擦除厚度单位，并让 tol2 窗放弃
已获全带核准的候选版；方式 A 多一次压印，换取每窗取得按带核准的合适底版。

**混版合印挂起**：物理合印只有一张底版。对方式 A 的两窗发 `joined=true`
请求时，机台按当前实测容差选出 `trial+standard` 两套底版，请求不压印、
不耗窗、不增次数，而是落一条状态 `pending` / `reason=mixed-backing-join`
的可回读挂起回执（含每窗计划底版、容差、工位料量与 `planned_impressions=2`）；
`GET /receipt/{form}/{ref}` 或 CLI `receipt` 可回读，原请求号重送返回同一
回执。随后 `low-approved`、`high-old` 两个分窗请求正常交付，挂起号再次重送
仍为同一挂起回执。这是印台的物理同版拦截，许可本身经指纹校验为正确的按带许可。

**垫片 + 重启续印隔离场景**（纸样初始容差左 1、右 2，同一按带许可）：先经
HTTP 完成左窗（tol1∈[1,2]→trial，工位擦除 `[1,1,1,2,5]`，`removed=10`、
`wear=32`）；未印右窗用 `POST /shim` 合法换上补量 `3` 的 `raised` 垫片，
工作容差 `2→5`；退出并重启 `./run --room work/gsb-verify/rooms/shim-press serve`
后，SQLite 中纸态、垫片与左窗成品完整保留。右窗按**实测容差 5** 对照许可
范围（仅 `[1,2]` 获准，`[4,5]` 被否决）选用旧版 `standard`，在容差 5 的
独立料量序列上零擦除、零磨耗仍正常交付；回读左窗原成品、换垫片回执、
累计 `passes=2`，并用原右窗请求号 `right-after-restart` 重送，得到逐字相同
的原回执且压印次数不增加。

复跑命令（每次清空 `work/gsb-verify/` 后重建全部房间与台账）：

```sh
./scripts/verify.sh                 # 60 个单元测试 + 端到端 47 项核对
python3 -B scripts/verify_gsb.py    # 仅场景驱动；JSON 报告见 work/gsb-verify/verify-report.json
```

新增回归测试见 `tests/test_gsb_band.py`（全带峰值有理数、3/4 实压回读、
混版挂起/重送/分窗交付、保守合印对照、垫片后冷实例续印、HTTP 挂起）。

## 可选 Docker Compose

```sh
docker compose up -d --build
docker compose logs app
docker compose down
```

单容器默认仅绑定本机 23252。印台是本地模拟装置，账本用 SQLite。
