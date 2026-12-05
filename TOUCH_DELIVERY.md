# 触读交付办法（灯笼题，2026-12-05 本班）

本文件把“领提示 → 可反读盲文格页 → 同班接单/凭单/预约/耗纸审计”固定为一套可复跑办法。所有材料均来自本地 `examples/lantern.json`；没有联网、没有外部盲文库。

## 1. 合法来源与可见边界

灯笼题按原规则领取的两页为：

| 次序 | 原提问（只作来源元数据） | 实领公开段落 | 候选答案数变化 | 本轮排掉的完整谜底数 |
|---:|---|---|---:|---:|
| 1 | 现场可能是谁？ | `甲在场。` | 120 → 24 | 96 |
| 2 | 灯在哪间屋亮过？ | `北屋亮过灯。` | 24 → 6 | 18 |

别名 `alice/alice_l` 仍只算一个答案；120 是五个规范嫌疑人 × 四间屋 × 六件物的完整答案元组。`round` 输出保留旧字段 `eliminated`，并新增 `eliminated_count`、`candidates_before`、`candidates_after`，因此原命令仍能报告每一步排掉的人选/谜底数。

交接包 `Handoff`（`hintdesk/handoff.py`）只向制页间传递：

- 票号、库摘要、签名 receipt；
- 已合法交付段落的次序、逐字文本、内容摘要和来源步骤；
- 每步候选数变化。

它不包含 truth、page id、题库、未领分支、假设答案列表，也不包含“哪些版面能区分未领分支”的信息。制页程序只消费 `handoff.segments`；`handoff-verify` 用原 `Verifier`/`Engine` 重放签名 receipt，确认段落和计数仍由原规则产生。

## 2. Git 工作树与兼容调整

- 旧提交 `59dbc42` 另挂工作树：`.worktrees/lantern-old`（detached）。
  - 在该旧代码工作树中运行 office/booklet 两条原命令，均完成两页：
    `delivery-evidence/01-old-worktree/lantern-round-office.json`、
    `lantern-round-booklet.json`。
  - 旧代码签发的票号 `LANTERN-OLD-WT-20261205-01`，两段为
    `甲在场。`、`北屋亮过灯。`；独立复核剩 6 个完整答案。
- 兼容分支 `feature/handoff-output` 增加可选 `--handoff`、`--ticket` 和
  `handoff-verify`；随后以 `--no-ff` 合入本机触读交付线 `touch-delivery`
  （合并提交 `d2919f4`）。旧命令默认输出与 API 保持兼容。
- 新制页程序接在该合并之后：`hintdesk/braille.py`、`braille_table.json`、
  `pressroom.py`、`delivery.py` 与 `tools/` 下的复跑脚本。

复跑兼容交接：

```bash
python3 -m hintdesk.cli round examples/lantern.json \
  --route office --ticket LANTERN-TOUCH-A-20261205 \
  --handoff delivery-evidence/02-positive/A-handoff.json
python3 -m hintdesk.cli handoff-verify examples/lantern.json \
  delivery-evidence/02-positive/A-handoff.json
```

主交付票 `LANTERN-TOUCH-A-20261205` 的交接号为 `HO-95b4eef0a1225049`；office 与 booklet 两路线对同一票、同一选择生成的 canonical receipt 完全相同，记录在
`delivery-evidence/02-positive/route-equivalence.json`。

## 3. 格译表、纸宽与格页

`hintdesk/braille_table.json` 是本馆约定的六点点码表：一个源字符对应一个有效字格；点号按左列 1/2/3、右列 4/5/6 编号。表覆盖灯笼库全部页文本字符；未知字符直接报错，不静默替代。

纸型（`hintdesk/pressroom.py:PAPERS`）：

| 纸型 | 字格列数 | 用途 |
|---|---:|---|
| `standard-cell32` | 32 | 一般整页/旧第一页证据 |
| `wide-continuous-cell20` | 20 | 宽纸；可把两段连同一个空隔格排在同一连续行（需 11 格） |
| `narrow-a-second-cell8` | 8 | 台上唯一窄纸；可制甲第二段（6 格），但不能单行连续排两段（需 11 格） |
| `too-narrow-one-cell` | 0 | 宽度小于一个 5 mm 字格节距；不能容纳一个有效字格 |

三种版面：

- `segment_lines`：每段一行，逐行反读；
- `continuous_line`：按次序把两段排在同一张连续纸的同一行，段间一个空字格；
- `reflow_book`：统一重排/换行的整册式版面。

每个成功任务写出三类文件：

- `<job>.braille.txt`：只含 Unicode 六点点码格页，是实际压纹源；
- `<job>.cells.txt`：点矩阵与同表反读审计；
- `<job>.page.json`：每行每格回查 `segment_order/segment_id/step_index/content`。

压纹后会重新从磁盘读取 `.braille.txt`，用同一格译表反读；只有与源段逐字一致才记为 `embossed`。

## 4. 规定的两次去向检查

完整复跑脚本：

```bash
python3 tools/run_touch_delivery.py
```

结果目录 `delivery-evidence/`：

1. **正单（两页已合法领妥、纸宽足够）**  
   `02-positive/segment-pages/A-POS-SEGMENTS-20261205.*` 实读为
   `甲在场。` / `北屋亮过灯。`；宽纸连续行
   `02-positive/continuous-wide/A-POS-CONTINUOUS-20261205.*` 反读为
   `甲在场。 北屋亮过灯。`；整册重排也逐行一致。

2. **从领用记录只拿掉第二段**  
   未篡改签名 receipt，而是把保留的第一段做成单独合法记录
   `LANTERN-TOUCH-PARTIAL-FIRST-20261205`
   （交接号 `HO-0d16c56c711d45c8`）。制页间去向为
   `03-routing/partial-first-output/ROUTE-PARTIAL-FIRST-20261205.*`，
   只交出 `甲在场。`；系统不会补造被拿掉的第二段。原完整 receipt 仍保留在
   `02-positive/`。

3. **恢复两段后换成容不下一个有效字格的纸**  
   `ROUTE-FULL-ZERO-WIDTH-20261205` 状态 `rejected_width`，原因
   `paper_has_zero_cell_columns`；不创建格页文件、不记压纹成功、不耗纸。
   另保留窄纸连续排冲突：`ROUTE-NARROW-CONTINUOUS-20261205`
   因 `line_needs_11_cells_paper_has_8` 被拒。

机器可读汇总：`delivery-evidence/run-summary.json`、
`03-routing/routing-results.json`。

## 5. 同班接单办法与甲/乙场景

本班采用以下接单规则：

1. **先验源，后制页**：`handoff-verify` 通过且格译表覆盖全部字符，才允许压纹。
2. **只按实领段落出页**：记录里有几段就制几段；缺失段不推断、不补题库内容。
3. **旧页不回收**：读者已持有的第一页只做关系核验，不要求要回，也不重复消耗当日新纸。
4. **预约纸优先**：乙已预约的宽纸 `SHEET-WIDE-B-P1-01` 专用于乙第一段；不把它改配给甲的连续复读。
5. **续页优先化解当日冲突**：甲已有可独立读的第一页，台上窄纸
   `SHEET-NARROW-A-P2-01` 正好容纳第二段；因此甲接受
   `continuation_pair`（旧第一页 + 窄纸续页），两人开课前各完成一次压纹。
6. **进课凭单只发给反读成功的成品**：凭单关联票号、页号、反读文字和版面形态；触读课认
   `continuation_pair`、`unified_reflow_book`、`single_readable_segment`。
7. **无人复读位单独按宽纸连续规则处理**：甲的预约
   `REREAD-A-CONTINUOUS-20261205` 需要同张连续两行/同一连续排下的两段，共 11 格；当日可用宽纸已归乙，窄纸只有 8 列，故状态为
   `rescheduled_after_restock`、`attended=false`。下班后
   `SHEET-WIDE-A-REREAD-RESTOCK-20261205` 入库（`2026-12-05T18:30+08:00`），
   下一预约 `REREAD-A-NEXT-20261206` 才具备条件；不倒记今天取件或参加。
8. **失败不补考勤**：任何 `rejected_width` 任务不产生凭单；若读者因此今天未拿到成品，甲乙与带班老师接受另约，末次课和甲的无人复读位均不得补记已参加。证据中保留 `failed-width-control` 的 `rescheduled_not_attended` 规则记录。

本班实际出具：

- 甲凭单 `VOUCHER-LAST-CLASS-A-20261205`：
  - 旧第一页 `A-OLD-P1-20261205`，反读 `甲在场。`，纸页归甲、不回收；
  - 新窄纸续页 `A-CONT-P2-NARROW-20261205`，反读 `北屋亮过灯。`；
  - 与票 `LANTERN-TOUCH-A-20261205`、交接 `HO-95b4eef0a1225049` 的 order 1/2 内容摘要逐一对应。
- 乙凭单 `VOUCHER-LAST-CLASS-B-20261205`：
  - 票 `LANTERN-TOUCH-B-20261205`、交接 `HO-caf24500a895aaf4`；
  - 宽纸第一页 `B-WIDE-P1-20261205`，反读 `甲在场。`。
- 考勤：甲、乙均 `admitted` 到 `TOUCH-LAST-CLASS-20261205`；甲无人复读位今天未参加。
- 耗纸：甲旧第一页为班前已耗/读者持有；本班新耗窄纸 1 张、乙宽纸 1 张；两个宽度拒绝任务耗纸 0；下班后补宽纸 1 张供次日复读。

审计文件：

- `04-class-delivery/vouchers.json`
- `04-class-delivery/attendance.json`
- `04-class-delivery/relationship-a-old-page-to-records.json`
- `04-class-delivery/reread-reservation.json`
- `04-class-delivery/inventory-and-paper-audit.json`
- `04-class-delivery/delivery-ledger.json`
- `04-class-delivery/class-delivery-audit.json`

## 6. 交付提交的第二工作树与换段复跑

完成上述程序并提交到 `touch-delivery` 后，再把该交付提交另挂一个工作树。在该工作树中运行：

```bash
python3 tools/run_final_worktree_check.py \
  --outdir /workspace/delivery-evidence/05-final-worktree
```

该脚本保留“前票/后票”编号：前票使用原两段；后票把第二段提示从
`灯在哪间屋亮过？ / 北屋亮过灯。` 换成
`少了什么物件？ / 少了一支烛。`，复跑零格纸冲突，并用窄纸实读交换后的两格页。
编号链接写入 `05-final-worktree/ticket-link-ids.txt` 与
`final-worktree-manifest.json`。

## 7. 测试

```bash
python3 -m unittest discover -s tests -p 'test_*.py' -t tests
```

当前 63 个测试全部通过，其中新增覆盖：交接计数/防篡改/CLI、全灯笼字符格译往返、格页磁盘反读、宽度拒绝、A/B 凭单与复读改约策略。
