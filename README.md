# 市立工艺馆导览台

布展员按当日展陈布置单提交检查点、有向通道和实测米数。接待员据此给访客发卡并提供走法。厅端记录实际撤门，场务用实际回执核对原单。闭馆人员按原号核对到访顺序和撤门结果。

## 本机运行

需要 Python 3.11 标准库。每个场馆状态目录由一个服务实例独占，HTTP 服务串行处理该场馆的请求。

```sh
python3 -B -m desks.bootstrap --state ./state --config samples/venue.json --port 8000
```

服务监听 `127.0.0.1`。配置包含两个不同的厅名及门号到厅名的映射。厅名由小写英文字母开头，后续可用小写字母、数字、连字符或下划线，最多 64 字符。状态目录中的 `desk.sqlite3` 保存修订、导览卡和联网单，两个 `hall-*.sqlite3` 分别保存各厅实际门状态与动作。同一目录重开只补缺失门，变更原有门的厅归属会使初始化失败，原记录继续有效。

## JSON HTTP 接口

成功为 HTTP 200。下列对象展示输入或响应字段。路径中的标识及查询值按 URL 规则编码。JSON 请求体上限为 1 MiB。名字使用非空字符串，节点号使用 JSON 整数。错误响应为 `{"error":"错误码"}`。

| 方法和路径 | 输入 | 成功响应 |
| --- | --- | --- |
| `POST /revisions` | `revision`、整数数组 `nodes`、检查点名到节点号的对象 `checkpoints`、边数组 `edges`。边包含 `id`、`from`、`to`、`metres`，可选 `door` | `revision` |
| `GET /routes/{revision}?start=P&end=T` | 每个端点为检查点名或节点号的十进制字符串。重名时采用检查点 | `edges`、`metres` |
| `POST /cards` | `revision`、非空有序检查点名数组 `checkpoints` | `id`、`revision`、`checkpoints` |
| `POST /cards/{id}/checkin` | `checkpoint` | `id`、`reached`、`next_checkpoint`，末站后为 `null` |
| `POST /cards/{id}/finish` | 空对象或空请求体 | 原卡完整记录 |
| `GET /cards/{id}` | 卡号 | `id`、`revision`、`checkpoints`、`checkins`、`next_checkpoint`、`finished` |
| `POST /doors/{id}/close` | 联网请求号 `request_id` | 已核认的 `request_id`、`hall`、`door_id`、`action_id` |
| `GET /door-orders/{id}` | 联网请求号 | 同一份已核认回执 |

节点、检查点和边号在同一修订各自唯一。边端点必须存在，长度为正整数米，门号须已登记，省略 `door` 或传 `null` 表示通道无门。相同修订号和规范化定义可以复领，录入顺序不影响定义。查路沿声明方向，关闭的门会移除该门的所有关联边。等长路径按完整边号序列的字典序选首条。同点到同点返回零米和空边数组。

发卡读取一次实际开放图，逐段核对固定行程。首站也须签到，签到只推进下一站。结卡要求末站已经签到。闭馆按原号读回记录时按实际签到位置还原顺序。未结卡从最近签到点起保护余下每个相邻路段，未签到时保护全程。单站卡和已经签到末站的卡没有待走路段。

联网撤门先做影响核对，再由所属厅在同一事务内关闭门并记实际动作，随后由台端核认。影响拒绝不会形成待办。已受理但厅端未提交的原单可按原号重新评估。厅端提交后失答时，预览已能反映实际关门，查单仍显示待核认。同参续办优先复领取得原厅端动作，其他单的动作不能充当原单结果。

| HTTP 状态 | 业务含义及错误码 |
| --- | --- |
| 400 | 请求结构、图、检查点或查询非法，例如 `invalid_edge_endpoint`、`invalid_metres`、`unknown_checkpoint` |
| 404 | 未知修订、端点、门、卡或联网单，例如 `unknown_revision`、`unknown_door`。有效端点间断路为 `no_route` |
| 409 | 修订内容冲突、发卡断路、签到越序、卡已结或尚未完成、撤门影响在途卡、已关门、原单异参或待核认。对应 `revision_conflict`、`unreachable_card`、`checkin_out_of_order`、`card_finished`、`checkpoints_incomplete`、`unsafe_close`、`door_already_closed`、`request_conflict`、`order_pending`、`passage_conflict` |
| 413 | 请求体过大，`body_too_large` |
| 502 | 厅端实据与原单不符，`receipt_mismatch` |
| 503 | 厅端交件、存储或实据暂不可用，`hall_unavailable`、`storage_unavailable`、`receipt_pending` |

看护通道（仅当配置 `passage_door` 时开放，见 `PASSAGE.md`）另用 404 的 `unknown_edge`（卡原修订中未知的边）、`unknown_passage`（该卡未知的通道任次）；通道业务失格统一为 409 的 `passage_conflict`。撤门受理待实出时，`POST /doors/{id}/close` 与 `GET /door-orders/{id}` 返回 HTTP 202 及已公布出口，不使用上表的 4xx 错误码。

## 一天剧本与回归

1. 以 `samples/venue.json` 初始化东、西厅门表。
2. 布展员将 `samples/morning.json` 发给 `POST /revisions`，接待员得到 `morning` 修订号。
3. 预览 P 到 T。东路 `a,b,e` 共 7 米，西路 `c,d,e` 共 9 米。
4. 发行 P、Q、T 三站卡，保存卡号并办理 P 的签到。
5. 以 `take-down-east` 办理 E 门的联网撤门，读取实际厅端动作号。
6. 预览改走 `c,d,e` 共 9 米。卡仍在途时撤 W 会被拒绝。
7. 访客到 Q、T 依次签到并结卡。
8. 重开同一场馆并按原号读取，东门仍关闭，原单、卡面和签到顺序保留。

```sh
python3 -B check_project.py
python3 -B -m tests.test_http_workday
```

第一条命令使用平台提供的完整回归入口。直接运行 unittest 时使用 `python3 -B -m unittest discover -s tests -t .`。第二条命令用测试临时目录及环回 HTTP 执行一天剧本，断言通过后输出实际绕行、关门、结卡和重开读回结果。完整回归还覆盖同距定序、修订原子拒绝、单站卡与越序、后续路段保护、厅端及台端提交失败、交件扣留、失答复领和初始化归属冲突。
