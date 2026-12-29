# 交易级案例：GNN 检出、heuristic 漏检、人工判定的三明治（含标签真/假）

> 数据：`platform/output/gnn_models_simple/test_cases.json`（test split）、`platform/output/cases/heuristic.slots.jsonl`、
> 原始区块 `platform/data/block_<slot>.parquet`。解析用 `sandwich/parsing/idl.py` 的官方 IDL，资金流用 `meta.pre/postTokenBalances` + fee payer SOL 差。
> 本文所有结论都落到**单笔交易（signature）**，不再只讲 slot。

## 0. 结论先行

| 级别 | 指标 |
|---|---|
| 交易级（node，阈值 0.69） | TP 484、FP 611、FN 163、TN 84,664；Precision 0.442、Recall 0.748、AUC 0.995 |
| 图级（slot，阈值 0.29） | TP 87、FP 52、FN 4、TN 454；Precision 0.626、Recall 0.956、AUC 0.968 |
| **GNN 节点预测为正、heuristic 未命中的交易** | **983 笔**（其中节点标签=1 的 402 笔，节点标签=0 的 581 笔） |
| 本文给出的案例 | 标签=1 四组（A–D）、**标签=0 两组（E–F）**，均逐笔解码核实 |

关键结论：**GNN 的增量在交易级全部发生在"方向标签不可用"的场景**——CLMM 的 `swap_kind='swap'`、PumpSwap 名义反向、Raydium v4 无 IDL。启发式必须先拿到 `buy/sell` 才能配对，所以整条链路直接断掉；GNN 靠 `signer` 边、双向 `precedes` 顺序边、wallet 余额特征和异构消息传递，在**没有方向标签**时也能把同一钱包的前后两笔夹住一段异 signer 交易识别出来。

---

## 1. 标签字段怎么读（每个案例表都会标明）

- `is_sandwich` / `sandwich_role`：图节点上的 ClickHouse `sandwiches_nobundle` 标签，role ∈ {frontrun, victim, backrun}；
- `label`：`test_cases.json` 导出的节点标签（1=三明治，0=非三明治），与 `is_sandwich` 一致；
- `GNN节点分` / `节点判定`：模型对**单笔交易**的 sigmoid 分数（阈值 0.69）与二值预测；
- `heuristic`：该交易是否被 `detect_sandwich` 命中（本文案例全部为"未命中"）。

注意：**受害者交易常常是 FN**（节点分 < 0.69），GNN 主要把先手/后手判成 TP，再靠图级 pooling 把 slot 判成正样本；因此"图分高但受害者节点分低"是正常现象，下表会如实列出。

---

## 2. 标签=1 的案例（GNN 节点 TP）

### 案例 A：slot 345601034，PumpFun 内盘连续三笔

图级：label=1 / pred=1 / 图分 **0.861**；heuristic：整 slot 未命中。
token `FSfNAU9MLMKf2RNmbmV9KwRFwL4yQzAuUmY26BApump`（PumpFun bonding curve）。

| pos | 签名 | signer | 标签角色 | is_sandwich | label | GNN节点分 | 节点判定 | heuristic |
|---:|---|---|---|---:|---:|---:|---|---|
| 1318 | `44hN15d3ZdJTAeD59o95bf9yXXuy7Vzaqrub7315BYzmJwGpA4Do6B76qX4RNRQbWn33m1vHcXNsehcCJs2zbQFZ` | `798e4X9zGk9SsEH5KPoZAEPLYhNP44PMZ5brWJPz5Mey` | frontrun | True | 1 | 0.907 | 正 | 未命中 |
| 1319 | `61fttDbLSoMroWXF5chz2Dz5bJPFp49n957hHyGM6TLx25nmgL8FGiUqoakWk7eXHbvDNBT1XENuQ8twQkjb34fG` | `6HvingXQv34d8fVibKCgHWbDcB4yXanwCBcbtz2L29J7` | victim | True | 1 | 0.644 | 负(FN) | 未命中 |
| 1320 | `37TjdT9aAs4SWiKBvwxFxqV5kFYaFDZdPFKddEGM5bejbZLgcLXdCyAzrnG4RQsKaZnxNKdqPqeA3WWUQmfAbpFU` | `798e4X9zGk9SsEH5KPoZAEPLYhNP44PMZ5brWJPz5Mey` | backrun | True | 1 | 0.917 | 正 | 未命中 |

逐笔解码：

| pos | 指令（IDL） | 实际资金流 |
|---:|---|---|
| 1318 | `pump.buy(amount=4,420,095.629097, max_sol_cost=0.172648373)` | 花 0.174692653 SOL 买 4,420,095.63 枚 |
| 1319 | `pump.buy(amount=11,656,337.127787, max_sol_cost=0.463488)` | 花 0.465486588 SOL 买 11,656,337.13 枚 |
| 1320 | `pump.sell(amount=4,420,095.629097, min_sol_output=0.172648374)` | 卖**同一数量** 4,420,095.63 枚，得 0.175474499 SOL |

人工判定：**是**。三条连续、买卖数量完全相同；`min_sol_output = max_sol_cost + 1 lamport` 是保证不亏的保护参数；受害者买入量是先手的 2.6 倍。攻击者 SOL 净 **+0.000781846**、代币净 **0**。

### 案例 B：slot 345600888，PumpSwap 单受害者

图级：label=1 / pred=1 / 图分 **0.733**；heuristic 未命中。
token `QWA6WEVWsTWsTpuFkxFwYUdzZ4kkRaEPntPpcCVpump`（PumpSwap，base=WSOL）。

| pos | 签名 | signer | 标签角色 | is_sandwich | label | GNN节点分 | 节点判定 | heuristic |
|---:|---|---|---|---:|---:|---:|---|---|
| 1126 | `2TxKYvDkXZe4gpEoyNpuH1vgJzQG3FVugxfaQR3xidj9mSC39QBviFj33K3vWJ1yJSjpp1iJssp8zAioxMLr22hw` | `BjXk8uTEVu1bwdy33Zg9M4NsZ1dy56RNpKu2C4jKnAAL` | frontrun | True | 1 | 0.878 | 正 | 未命中 |
| 1189 | `5HzVo2WoFSaoxC1sABTs4MKV27yqQd9KttFMXG7mLXVKGBuMXxeyGtJfHZMdNyGMoAaAnBMZVeFNcr1z9e6PZYyy` | `H5HTZ8vhe6HKze1hMJU4hq8WP5PJTTqt3jGLAndfz53u` | victim | True | 1 | 0.351 | 负(FN) | 未命中 |
| 1221 | `4rNrdb52pZjGjXY64Y78raLDqCb2J4tr8AfBm2TJRvqT46mHT449V3ngxpQzPGEG2vjmJrUj22eSSFzyPSQxPtsF` | `BjXk8uTEVu1bwdy33Zg9M4NsZ1dy56RNpKu2C4jKnAAL` | backrun | True | 1 | 0.881 | 正 | 未命中 |

| pos | 指令（IDL，`sell`/`buy` 以池 base=WSOL 命名） | 用户视角资金流 |
|---:|---|---|
| 1126 | `pump_amm.sell(base_amount_in=0.4 SOL, min_quote_amount_out=542,261.14)` | 付 0.4 SOL **买入** 555,580.35 枚 |
| 1189 | `pump_amm.sell(base_amount_in=0.4 SOL, min_quote_amount_out=540,021.37)` | 付 0.4 SOL **买入** 555,648.85 枚 |
| 1221 | `pump_amm.buy(base_amount_out=0.572933 SOL, max_quote_amount_in=844,791.51)` | **卖出** 801,042.43 枚，得 0.572918 SOL |

人工判定：**是（卖出侧/清库存型）**。先手与受害者同向买入，后手卖出 80.1 万枚（≈先手 55.6 万 + 自有库存 24.5 万）；攻击者 SOL 净 **+0.1729**、代币净 **−245,462**。
启发式漏检原因：外层 `sell` 实际是买、`buy` 实际是卖，规则要求的 `buy→sell` 配对被反转；同一 swap 的 inner CPI 还以 `swap` 重复出现。

### 案例 C：slot 345600267，Raydium CLMM 单受害者

图级：label=1 / pred=1 / 图分 **0.887**；heuristic 未命中。
token `DiMTKUYXe7UZMJcQmYbMLv2Ubbi2Vq4QMN7NBQosd86x`。

| pos | 签名 | signer | 标签角色 | is_sandwich | label | GNN节点分 | 节点判定 | heuristic |
|---:|---|---|---|---:|---:|---:|---|---|
| 921 | `3TjRXESuVVeYzB7iSidNHQj5YZe2PruDBXM76jJvLocnfk4hMF4JNRDMAiAK3qavWnyabKk8yAAc9uapxVEZpQSb` | `HG8vXW23uZGs8T2QsSjr8H3VAo5L4FTBTnTgDsxiETiL` | frontrun | True | 1 | 0.957 | 正 | 未命中 |
| 1113 | `2su9t8ic6yEAzTdpL5gWu6T4UFnz5SLNnm9J5rQ7csHGkvqemjFJZ8KVYutFPdG2N9j2LnCYb3mcJdAh6Se8AF6p` | `4siqbCV35yPP7V7Ahqb7SWuUQfv9pqVB9WRYnyYgUNi5` | victim | True | 1 | 0.683 | 负(FN，差 0.007) | 未命中 |
| 1208 | `AzdHQzf9iHNgLE3bdzJGP47eE4C8yq8W9vbYDX8pRFszPCR4YoVj8ACaeXkUpvHr6SgLfWtFJhP3gNmmUuoVqDG` | `HG8vXW23uZGs8T2QsSjr8H3VAo5L4FTBTnTgDsxiETiL` | backrun | True | 1 | 0.943 | 正 | 未命中 |

| pos | 指令（`raydium_clmm.swap_v2`） | 实际资金流 |
|---:|---|---|
| 921 | `amount=30,000,000 (0.03 SOL), is_base_input=true` | 花 0.03 SOL 买 148,694.11 枚 |
| 1113 | `amount=40,000,000 (0.04 SOL), is_base_input=true` | 花 0.04 SOL 买 198,159.82 枚 |
| 1208 | `amount=673,361.434841 (token), is_base_input=true` | 卖 673,361.43 枚，得 0.135787618 SOL |

人工判定：**是（卖出侧）**。同一钱包先买、受害者同向买、其后卖出更大仓位；SOL 净 **+0.1058**、代币净 **−524,667**。
启发式漏检原因：CLMM 三笔 `swap_kind` 全为 `swap`，事件表为空；方向其实可由 `is_base_input` + 余额差恢复，但规则没做。

### 案例 D：slot 345600420，同一 slot 内多组三明治

图级：label=1 / pred=1 / 图分 **0.997**；heuristic 未命中（同时踩中 CLMM `swap` 与 PumpSwap 反向）。

`8wTpaygahHpPqi1AKtty65kUeBG3CQXyiQP7LCHiatJ` 这一组：

| pos | 签名 | signer | 标签角色 | is_sandwich | label | GNN节点分 | 节点判定 | heuristic |
|---:|---|---|---|---:|---:|---:|---|---|
| 712 | `4M41Gc517nSQ6oo1bN4btutQZv3iR2amL2it1vVHLHLgySZdwaXhpGSmMosxs1xs1YJGKA8rdUSN7noPvMSKaWer` | `8wTpaygahHpPqi1AKtty65kUeBG3CQXyiQP7LCHiatJ` | frontrun | True | 1 | 0.991 | 正 | 未命中 |
| 768 | `2onA1f9PdBv8UjGjEqF34Jspho9Gbn3AHrfk9Qgux8FUn8yxJbpTnkeseumXuhVcrJGVJcrq3nEhaCUVTu1AFh8P` | `8P91igUJfD58iPhKhCQHpf6wQT4cHoN9Zhy7Z9cf849T` | victim | True | 1 | 0.709 | 正 | 未命中 |
| 890 | `3GcsnMDjzB8oGsNCjMmAKben1RD6PreKMp7zXPgXtpdjoyujt4zjhJXE9SJL3awWY6QcRKaLFXKZoUHBJJVAeUov` | `HBYSgx4Qgm4hALfravTyRDYSea4mcbfboZC4aKkFoGF` | victim | True | 1 | 0.709 | 正 | 未命中 |
| 1403 | `Gr3HkBMmZuYp4Esj7KUAGAaKszrdCgy3aYuvgLtYxFc3Wz4udbchfDwdzQW9UaSBmXWJSRaP3FBZ6qpJgcn4rD2` | `8wTpaygahHpPqi1AKtty65kUeBG3CQXyiQP7LCHiatJ` | backrun | True | 1 | 0.993 | 正 | 未命中 |

| pos | 指令（IDL） | 实际资金流 |
|---:|---|---|
| 712 | `pump_amm.sell(base_in=0.5 SOL, min_quote_out=713,733.49)` | 付 0.5 SOL 买 743,067.35 枚 QWA6WE |
| 1403 | `pump_amm.buy(base_out=1.345364 SOL, max_quote_in=2,102,885.39)` | 卖 2,028,084.98 枚，得 1.345349 SOL |

同 slot 还有另外两组（说明 GNN 能在混杂 slot 里逐笔定位多个团伙）：
- `G5iCZ8Vm3CWiRLXw1PgMVKdi7JC6adBjxx1B2t9z66i4` 的 CLMM：641 `4xBhLoqHUAao4iXse9Q35etpQA1BNSYA9LiX1mgKmS3mqpYajonrtBBA7Xn5J3Wkh73nwQikbo2QzbGBLVRoNR11` → 645 `3bt276yUjeQCfQaVxKjKYqY4mG1jdxdq5otgYWTb48te9v2TDALVj1zQZ6uJ7avBJ1mQtc6K7gS3HKoMsYbrE2u2` → 766 `2vHJ9CoRLbXfqh4nvpiyykDvB5AKYpRP58yrdTZaD4bTkFa6VXdCeZ7PEU6VWdha6YyaTb5cfbrUaxNwXVL4i462`；
- `3NGSzAmRoC5c2ugLVG8excmurHRd4wXaWzwbDuF4qTfv` 的 PumpSwap：1073 `5pdd2XKeRs3yrQNPvgH1exJzvJNsXiomDA2ouA8Zt8bLyivEmFq8S4uf3Pj5fqzrXWK223KsmfL6mUt4HYXc2Rfs` → 1316 `vUusa5VepXbzhTrBNQN3uJCbiP5eiBwyGKHNK11vv8m7d8UZBBwjkHJgZxpfJj5bUwVbrt3oYgMygw7NvCWN6ae` → 1361 `67U4d5KMMvtkdcoMzwmBmuuEikf3dT1iRP9KPU9VTMtFGv3W4mCzY5ymK2whspVZFuS3cmng1np65Do6p4FbQLtF`。
`8wTpaygahHpPqi1AKtty65kUeBG3CQXyiQP7LCHiatJ` 组攻击者 SOL 净 **+0.8453**、代币净 **−1,285,018**。

---

## 3. 标签=0 的案例（GNN 节点 FP，人工判定为真三明治）

### 案例 E：slot 345600239（**整 slot 标签=0**，GNN 图分 0.814 判正）

图级：label=0 / pred=1 / 图分 **0.814**（即图级 FP）；该 slot 的 `sandwiches_nobundle` 没有记录，图中节点也**没有写入 `is_sandwich` 字段**（值为 `None`），`test_cases.json` 里对应节点标签为 0。
token `CtTZo7y4tjHoTnL58iQ87iRVzz4gNSCLN1BU5PtBAtzq`（Raydium CLMM）。

| pos | 签名 | signer | 标签角色 | is_sandwich | label | GNN节点分 | 节点判定 | heuristic |
|---:|---|---|---|---:|---:|---:|---|---|
| 1106 | `4ioM39GaQNt1fkwUEcufbjiaXfa2dZ7fGmuGDk5W2RAEpwdA4q4QuvZ1LYuasiNLMzy68hX5MrWooUVWmvQu88PU` | `BMLiDXJPSJCMhMTtnGQVa5VrvBybTzZmCNhjfYds9bhr` | （无标签）人工=frontrun | None(未标注) | 0 | 0.842 | 正 | 未命中 |
| 1364 | `4rRntz67cRteSc19gCr6sVaEQbZzATMr8Jgj2jLKNXm8LwX5iKnJHght5dbNej9bYnKcUTcLKBtogkRbiQ8Wz6Ny` | `5Pfu9iycFxX2xrN5hC8wyyabpbbvpiTngCpunzPaaGnn` | （无标签）人工=victim | None(未标注) | 0 | <0.69 (TN) | 负 | 未命中 |
| 1365 | `Jw9kpejgjhTrj6WCxQyoqjWWgok4paQtgMidQbQKoutJQNPszt9sNQZUwMgko8P1c8h3EN7zo6jM6JzbbraZkyc` | `N98F5TeLYK6GexF7h7YiU2CRfbpr8nzTB5tSSEAsxsW` | 反向卖单（非受害者） | None(未标注) | 0 | <0.69 (TN) | 负 | 未命中 |
| 1366 | `45okYQ1Nm1xhkJWuCGUK9urGzdWg4cp5aKH6BFrwf9xF54NBuugt9FKm3ayQGi2kfFGzfdrCnT8LhF5JDmcFEXmG` | `BSeoorjPwjj2aTxz8cxL2vnEW5D22EGzVX6Wy9x8362f` | （无标签）人工=victim | None(未标注) | 0 | <0.69 (TN) | 负 | 未命中 |
| 1367 | `VnCBCgVdXhnKiYLeCTv8ZFe1G4f5tcGJ7x211zGHNsxrMnYhKq2ja6pHBupCp4B9vAkQ2Qzmz5Zm2S6X5qNLSUc` | `BMLiDXJPSJCMhMTtnGQVa5VrvBybTzZmCNhjfYds9bhr` | （无标签）人工=backrun | None(未标注) | 0 | 0.846 | 正 | 未命中 |

逐笔解码（`raydium_clmm.swap_v2`）：

| pos | 资金流 | 说明 |
|---:|---|---|
| 1106 | 付 **0.406574 SOL** 买 **1,334,085.42 枚**（`other_amount_threshold=1`，无滑点保护） | 先手 |
| 1364 | 付 **0.498248 SOL** 买 **1,634,042.60 枚** | 受害者 1（同向） |
| 1365 | 卖 1,276,756.10 枚，得 0.389397 SOL | 其他 bot 反向单 |
| 1366 | 付 **0.544436 SOL** 买 **1,783,535.80 枚** | 受害者 2（同向） |
| 1367 | 卖 **1,381,083.98 枚**，得 **0.421711 SOL** | 后手 |

人工判定：**是真三明治**。买入价 0.406569/1,334,085.42 = **3.0476e-7 SOL/枚**，卖出价 0.4217105/1,381,083.98 = **3.0535e-7 SOL/枚**，后手单价高于先手；前后两笔同 signer，中间夹着两笔合计 **1.043 SOL** 的同向买单。攻击者 SOL 净 **+0.015137**、代币净 **−46,999**，按闭环部分计算的价差收益 **+0.000786 SOL**。
启发式漏检原因：两笔 CLMM swap 都是 `swap_kind='swap'`，事件表为空。
标签为什么是 0：该 slot 在 `sandwiches_nobundle` 中无记录（可能是标签管线未覆盖/被过滤），**这正是 GNN 相对标签的增量**。

### 案例 F：slot 345602709（slot 标签=1，但这两笔节点标签=0）

图级：label=1 / pred=1 / 图分 **0.998**。攻击者 `5somMK1nuGWpzDBAGoN16ap4E2QR7PKdWvDFNoZnjWpF` 的两笔交易**不在标签表里**（label=0），却被 GNN 逐笔判正。token `CtTZo7y4tjHoTnL58iQ87iRVzz4gNSCLN1BU5PtBAtzq`。

| pos | 签名 | signer | 标签角色 | is_sandwich | label | GNN节点分 | 节点判定 | heuristic |
|---:|---|---|---|---:|---:|---:|---|---|
| 233 | `5erCXJdManND2ArgNEwAGus7vQpWPAi9ZeAVyfcfegE76jAtTXjhcrPACmwVfKRUfPzrndB9GgCuGsfSzHRdq5rY` | `5somMK1nuGWpzDBAGoN16ap4E2QR7PKdWvDFNoZnjWpF` | （无标签）人工=frontrun | False | 0 | 0.757 | 正 | 未命中 |
| 235/347/349/351/411 | 见下（5 笔） | 见下（5 个 signer） | （无标签）人工=victim | False | 0 | <0.69 (TN) | 负 | 未命中 |
| 412 | `vurJzEvuAgAXozen4uGvLEsxWJMiYSZAr5GeQGbsbQYcYrm17nNuxsnZUW8upbwXuZqHHnF9Hoo2kgFL74uR4pU` | `5somMK1nuGWpzDBAGoN16ap4E2QR7PKdWvDFNoZnjWpF` | （无标签）人工=backrun | False | 0 | 0.760 | 正 | 未命中 |

中间 5 笔同向买单（完整签名 + signer）：

| pos | 签名 | signer |
|---:|---|---|
| 235 | `4VoNJ3ZqfSzTSrsYrPN3tzkFr4MLnApoyRc8PTZV24exTSDYN8xfLjv4RRgveyZgYftYeR3YfAj6r4SJr7S9zZC4` | `DcgyciT2KfBiW5RD3E1kWmRonEsycGwrWRFNq4U25JhG` |
| 347 | `3Lj8Xaa2aaLQsc61VSRmcrYXE7361AVWb1yEPhqNTKhX6KXBkP7san579ndqTXH5q8zZbQewt4BA8kj6m47RuF9V` | `DThZ7PLZ4r9KPaJhTSwPi8a2ApsqSRs5ZKCTeHRSYZ2N` |
| 349 | `247F7jURKpNe5Yqo6KTtXFdhiwTKknzHL4gTWDqbcXrbsPgbq86bGppY5AXcEVEP4XbqvMPDtXx5Gfhx87pQ9qFE` | `AD3t3BzqXVnsbjGXXattwkJPt2EphcJvEimt63cSj5Ai` |
| 351 | `5hAMNfiGecsExnSSYnQxiLreigYt2MAhX4VDpawVTVqhSbc91BgwZZBoEwN17J8LLgnQ4q4EhSEdzgHTwZpFzrEE` | `ETXUGVbUenc6tTXvxQ8smpo9t6vj7W9gHeiK2iSX45wD` |
| 411 | `2kVPJ28YDZCrEfNCa8MEwkPb3reiKNc99yjAyZMKsjNqTWGqBqKGmDYYjEpNq7P7PYSrZVyq8jZJmJWDYao4JLJf` | `GDsR4ZcBB8VRpdon53EdeMXTtKAffZSwdvAnHEhVwbJf` |

资金流：233 付 0.350368 SOL 买 1,144,365.31 枚；412 卖 1,368,498.86 枚得 0.420032 SOL；中间 5 笔同向买单合计约 **2.12 SOL**（另有 234/348/350/410 四笔反向卖单，是其他 bot 的反向单）。
人工判定：**是**（先手—多受害者—后手，买价 3.062e-7 < 卖价 3.069e-7）；攻击者 SOL 净 **+0.069664**、代币净 **−224,134**。
启发式漏检原因：同为 CLMM `swap`，无方向事件。说明**节点标签为 0 并不代表不是三明治**，GNN 补回了标签漏标。

---

## 4. 交易级筛选：标签=0 的 581 笔里两类都有

对"graph_fp slot 内的 129 笔节点 FP"按 signer 两两配对（得到 61 对同 signer、同 mint、方向相反的往返），逐对检查中间是否存在同向异 signer 交易：

| 例子 | 结构 | 人工结论 |
|---|---|---|
| slot 345600239 `4ioM39GaQNt1fkwUEcufbjiaXfa2dZ7fGmuGDk5W2RAEpwdA4q4QuvZ1LYuasiNLMzy68hX5MrWooUVWmvQu88PU`/`VnCBCgVdXhnKiYLeCTv8ZFe1G4f5tcGJ7x211zGHNsxrMnYhKq2ja6pHBupCp4B9vAkQ2Qzmz5Zm2S6X5qNLSUc` | 买 → 2 笔同向买（1.04 SOL）→ 卖，卖价 > 买价 | **真三明治**（案例 E） |
| slot 345602709 `5erCXJdManND2ArgNEwAGus7vQpWPAi9ZeAVyfcfegE76jAtTXjhcrPACmwVfKRUfPzrndB9GgCuGsfSzHRdq5rY`/`vurJzEvuAgAXozen4uGvLEsxWJMiYSZAr5GeQGbsbQYcYrm17nNuxsnZUW8upbwXuZqHHnF9Hoo2kgFL74uR4pU` | 买 → 5 笔同向买（2.12 SOL）→ 卖，卖价 > 买价 | **真三明治**（案例 F） |
| slot 345601104 `5uLW7fXXvePCK1aARFREmBfWtWbU97N2M9EpUfNH7QCeFigiP1KbJiRG2hfRsKfLCUJgXQFjA34igeJdp2aeHuGa`(p280)/`56i4pYtHvu6k6bGnLEEQDu6WP3Subwct3mkC3asNP7EmHVBFnZm9DiJ57omXa2512cdre4DSs3DzPwWa38vsAvvd`(p1260) | 同一钱包买 49.8 万 → 卖 57.0 万，但中间**没有**同向买单 | **FP**：是同一钱包的仓位进出，不是三明治 |
| slot 345601116 `4KbDmwLZcip4XkLJffUFiRzyz3SpjuTVHbZU73Dt2J4wiuThy6AR2J1MA2Ldxym1TJTxav4bCKxUcGkws5shPGWd`(p893)/`QHQWkau6qTU25iRWjr9Ci6NadAvjNSe3GiqoGYMG5emePAif6bCcth7opy4DC12raADrQs1FuwW2F7aCmR21wyu`(p1367) | 先卖后买，中间全是**反向**买单（受害者方向相反） | **FP**：方向不构成三明治 |

即：节点 FP 里既有"标签漏标的真三明治"，也有"同钱包往返"和"反向夹"的假阳性——必须逐笔解码交易本来在做什么才能定。

---

## 5. 为什么 GNN 能逐笔命中、普通规则不行

异构节点：`transaction / swap / wallet / token_account / program / mint`；
关键边：`transaction executes swap`、`swap touches mint`、`transaction signer wallet`、**`transaction precedes transaction`（双向）**、`wallet own token_account` 等，并对关键边做反向，让交易节点能收到消息。

交易节点 14 维特征里对三明治最关键的：

| 特征 | 作用 |
|---|---|
| `position_in_slot`（原始值） | 保留 slot 内真实先后与距离 |
| `signer_count`、`prev_gap`、`next_gap` | 直接刻画"同一钱包前后夹击"（案例 A 的 gap=1、1） |
| `num_swaps`、`num_transfers`、`num_token_transfers` | 交易复杂度（路由/CPI/多跳） |
| `mint_count` | 同 mint 竞争者拥挤度 |
| `initiates_out` | 是否经过聚合器/多程序 |

swap 节点用 `dex_id`、`swap_kind` one-hot、`is_inner`、`token_volume/sol_volume`、`arg_amount_*`；wallet 节点用 `sol_in/out`、`token_in/out` 与度数——因此在 `swap_kind` 缺失/反向时，模型仍能从**余额与拓扑**推断真实买卖。模型是 2 层 `HeteroConv(SAGEConv)`（hidden=64），图级 pooling + 节点级双头。

启发式（`sandwich/models/heuristic.py`）的硬前提是：同 mint、同 signer、`buy`(i) → 中间他人 `buy` → `sell`(k)。这 58 个 slot 的漏检分布：

| 漏检原因 | slot 数 |
|---|---:|
| Raydium CLMM 全部 `swap_kind='swap'` | 31 |
| PumpSwap 名义反向 `sell→buy` | 20 |
| Raydium AMM v4 无 IDL / `kind='other'` | 5 |
| PumpFun 无 `touches`→mint 边 | 1 |
| 混合 | 1 |

---

## 6. 人工剔除/降级的样本

| slot/tx | 现象 | 判定 |
|---|---|---|
| 345600633（`2yDK1YQmsEBAyD5Qhd17yVfAm5ieEVMskUjrXxdsumTs`、`DyPGGHTGKykBDR9Q2Yagycbqzyq17wNNQ4HersyRtvDa`） | Jupiter→Raydium v4，双方用**完全相同的 0.0064 SOL** 买几乎相同数量，后手卖回约 0.006216 SOL，净额 ≈ −0.00001 SOL | 更像**同额跟单**，非获利型三明治；不作正例 |
| 345600013（A8fXet / 8LZzo5） | 4 前手/22 受害者/4 后手，多个套利者在同一 token 上互踩，且部分“受害者”本身是同 signer 的往返 | 结构复杂，不作单例 |
| 345601104（7LAgPtRz 的两笔） | 同一钱包先买后卖，中间无同向买单 | **节点 FP 假阳性**，用于反证 |

> 说明：`test_cases.json` 的标签来自 ClickHouse `sandwiches_nobundle`（含 consecutive/signerSame/crossBlock/oppositeVictim/fromDiff/toDiff 等），本次导出未带获利字段；上表"SOL 净额/代币净额"是从原始区块余额差重算的现金流。对卖出侧案例，利润来自把自有库存卖在受害者抬高的价位；案例 A 代币净额为 0，SOL 净额即净利润。

---

## 7. 附：slot 级背景（前一轮口径，供对照）

| slot | GNN图分 | 角色(F/V/B) | 类别 | 攻击者 signer（前缀） | 攻击者SOL净额 | 攻击者代币净额 |
|---|---:|---|---|---|---:|---:|
| 345600420 | 0.997 | 3/4/3 | 混合(CLMM+PumpSwap反向) | 8wTpaygahH | +0.84533 | -1285017.6 |
| 345602276 | 0.874 | 1/2/1 | CLMM(swap) | MpYHbQKBmo | +0.65676 | -4025007.4 |
| 345602224 | 0.942 | 1/3/1 | CLMM(swap) | GzqUM3WqAM | +0.32725 | -2070122.3 |
| 345601664 | 0.976 | 1/2/1 | CLMM(swap) | BMHqgritEz | +0.26140 | -1750258.0 |
| 345601824 | 0.972 | 2/8/2 | 混合(CLMM+PumpSwap反向) | HaJdmnk5RB | +0.26056 | -283895.9 |
| 345600888 | 0.733 | 1/1/1 | PumpSwap(反向) | BjXk8uTEVu | +0.17290 | -245462.1 |
| 345600963 | 0.79 | 1/1/1 | PumpSwap(反向) | 5r8UG9q19q | +0.12313 | -218610.5 |
| 345600363 | 0.954 | 1/1/1 | PumpSwap(反向) | BjXk8uTEVu | +0.11412 | -176703.8 |
| 345600267 | 0.887 | 1/1/1 | CLMM(swap) | HG8vXW23uZ | +0.10577 | -524667.3 |
| 345600184 | 0.962 | 2/8/2 | 混合 | 3QmP8mQ94T | +0.09694 | -326217.8 |
| 345600115 | 0.966 | 1/1/1 | PumpSwap(反向) | 3QgeqaxdjV | +0.09452 | -162636.5 |
| 345600456 | 0.83 | 1/8/1 | CLMM(swap) | BGG85xiF3D | +0.05710 | -177455.5 |
| 345600772 | 0.986 | 3/6/3 | CLMM(swap) | AyXShpxiyV | +0.05014 | -191133.6 |
| 345601097 | 0.993 | 1/1/1 | PumpSwap(反向) | H5HTZ8vhe6 | +0.03858 | -53112.3 |
| 345602393 | 0.945 | 1/1/1 | CLMM(swap) | HG8vXW23uZ | +0.03728 | -241045.8 |
| 345600442 | 0.792 | 1/2/1 | CLMM(swap) | BHg8aJs8hz | +0.03169 | -140486.5 |
| 345602462 | 0.844 | 1/1/1 | CLMM(swap) | djLg3fTk4j | +0.03100 | -181318.5 |
| 345601864 | 0.886 | 1/1/1 | CLMM(swap) | 7hTxHmdjGf | +0.02745 | -213434.4 |
| 345602240 | 0.995 | 5/30/5 | CLMM(swap) | teU4k5PxbR | +0.02647 | -175825.7 |
| 345602555 | 0.831 | 1/3/1 | CLMM(swap) | 3VbqmseCqN | +0.01989 | -157501.2 |
| 345601927 | 0.927 | 2/2/2 | PumpSwap(反向) | HKiS8Cyrzj | +0.01844 | -24467.9 |
| 345602308 | 0.991 | 2/13/2 | CLMM(swap) | 7hTxHmdjGf | +0.01804 | -118139.7 |
| 345600789 | 0.86 | 2/10/2 | CLMM(swap) | BMHqgritEz | +0.01566 | -59751.8 |
| 345602561 | 0.963 | 1/2/1 | CLMM(swap) | DhTwa5RfaG | +0.00941 | -77709.9 |
| 345602640 | 0.85 | 1/2/1 | PumpSwap(反向) | 2h2NZALXeA | +0.00729 | -11702.1 |
| 345602904 | 0.788 | 2/2/2 | CLMM(swap) | CLHXWJHRRp | +0.00554 | -19595.3 |
| 345600305 | 0.985 | 3/6/3 | PumpSwap(反向) | CAGxZe4ooZ | +0.00383 | -13999.9 |
| 345600247 | 0.958 | 2/2/2 | PumpSwap(反向) | D8giS6AsA3 | +0.00232 | -8741.4 |
| 345601034 | 0.861 | 2/2/2 | PumpFun(no-mint) | 798e4X9zGk | +0.00078 | +0.0 |
| 345600633 | 0.795 | 2/2/2 | Raydiumv4/other | 2yDK1YQmsE | -0.00001 | +107.9 |
| 345602424 | 0.416 | 1/1/1 | Raydiumv4/other | DyPGGHTGKy | -0.00001 | +108.5 |
| 345602456 | 0.799 | 2/3/2 | Raydiumv4/other | 6DLrLM39kk | -0.00001 | +108.4 |
| 345602764 | 0.69 | 1/2/1 | Raydiumv4/other | 6DLrLM39kk | -0.00001 | +105.6 |
| 345602799 | 0.815 | 2/3/2 | Raydiumv4/other | DyPGGHTGKy | -0.00001 | +105.4 |
| 345601854 | 0.887 | 1/1/1 | CLMM(swap) | a8vEjEbUSz | -0.00001 | -148.6 |
| 345600013 | 0.953 | 4/22/4 | CLMM(swap) | 8LZzo5eCYR | -0.00002 | +2118429.8 |
| 345600315 | 0.873 | 1/2/1 | CLMM(swap) | 81oUrFU8sz | -0.00003 | +22.5 |
| 345600974 | 0.729 | 1/2/1 | CLMM(swap) | PCAPicmYs3 | -0.00004 | +39.4 |
| 345601816 | 0.724 | 1/1/1 | PumpSwap(反向) | 71ZaukTBjF | -0.00005 | +94.9 |
| 345601299 | 0.977 | 2/4/2 | PumpSwap(反向) | 9PdCdcjmy7 | -0.00014 | -657.4 |
| 345602379 | 0.947 | 2/2/2 | CLMM(swap) | FRxFdNhQt4 | -0.00167 | +8188.0 |
| 345602235 | 0.81 | 2/2/2 | CLMM(swap) | 3rPWRNuTdW | -0.00499 | +34726.7 |
| 345601508 | 0.969 | 2/5/2 | 混合(CLMM+PumpSwap反向) | FNeB6MxBSr | -0.00816 | +11838.9 |
| 345600067 | 0.954 | 1/2/1 | CLMM(swap) | HVaZxf1Skr | -0.01697 | +80418.1 |
| 345601072 | 0.745 | 1/2/1 | PumpSwap(反向) | 4d5YhPkfop | -0.01898 | +25669.2 |
| 345602108 | 0.877 | 1/1/1 | CLMM(swap) | 4siqbCV35y | -0.02074 | +136303.9 |
| 345600676 | 0.981 | 2/20/2 | CLMM(swap) | 4NJauaY7mi | -0.04986 | +178342.6 |
| 345600244 | 0.575 | 1/2/1 | CLMM(swap) | 67xtN2EHJB | -0.07948 | +264620.6 |
| 345602791 | 0.911 | 1/2/1 | PumpSwap(反向) | HaJdmnk5RB | -0.09897 | +157839.3 |
| 345602709 | 0.998 | 4/25/4 | PumpSwap(反向) | 8wTpaygahH | -0.09929 | +161298.3 |
| 345601089 | 0.981 | 1/2/1 | PumpSwap(反向) | 8qrFWFAnSQ | -0.11897 | +203009.7 |
| 345600454 | 0.976 | 1/4/1 | CLMM(swap) | 5g9FGN4FxL | -0.17388 | +965775.7 |
| 345602822 | 0.977 | 1/3/1 | PumpSwap(反向) | HPiWH43EaQ | -0.18972 | +302615.4 |
| 345602769 | 0.957 | 1/11/1 | PumpSwap(反向) | 23Q5hx2e1j | -0.19578 | +280761.5 |
| 345602844 | 0.625 | 1/1/1 | CLMM(swap) | FEjcEgKD9R | -0.21637 | +724073.3 |
| 345602400 | 0.886 | 1/3/1 | CLMM(swap) | 5ADDQBdTp5 | -0.41064 | +2543738.1 |
| 345600672 | 0.93 | 1/1/1 | CLMM(swap) | MpYHbQKBmo | -0.62498 | +2555395.2 |
| 345600592 | 0.828 | 1/1/1 | CLMM(swap) | GzqUM3WqAM | -0.64921 | +2712976.2 |
