# 社区版画装裱室

这是一个运行在本机浏览器中的校样工作台。印务员登记和冻结样张，台手按整刀确认页落刀并凭首执交付实物片，装裱员试装后固定成件，交班人签存并核对来自原幅的实际刀次。

## 运行

使用 Python 3.11 标准库。在项目根目录执行以下命令。浏览器打开服务打印的环回地址。

```sh
python3 -B -m desk.web init --db workroom.sqlite3
python3 -B -m desk.web load-demo --db workroom.sqlite3
python3 -B -m desk.web serve --db workroom.sqlite3 --port 8000
```

`init` 建立缺失的业务表和索引。`load-demo` 只在纸号不存在时登记样例原幅与草稿。再次导入会保留用户修订、已冻结样张以及实裁、取片、试装、成件和交班记录。`serve` 可直接初始化数据库，服务只监听 `127.0.0.1`。

完整正常回归由物化后的标准入口执行。演示使用独立临时库，从样例草稿实际走完切割、试装和交班。

```sh
python3 -B check_project.py
python3 -B -m desk.web demo
```

## 从样例办理一班

1. 用纸号 `BLOCK-01` 打开草稿。10×10 mm 原幅的纸纹沿 y。图框坐标是 `[1,3) × [6,8)`，每边留量为 1 mm。
2. 冻结草稿后按固定号打开样张。外框是 `[0,4) × [5,9)`。首次打开会把原幅的根片接纳到刀台。后续冻结使用新号，历史样张可按旧号打开。
3. 选择根片，输入 `x=4`，领取裁单并核对从 `(4,0)` 到 `(4,10)` 的整刀。保留此页。在另一个标签打开样张，现场沿 `y=5` 裁开根片，并凭现场首执取走上片。
4. 提交旧确认页。差异页保留原刀程，显示下片当前可裁的 `(4,5)` 到 `(4,10)`。选下片另领一张裁单，核对后才落刀。
5. 凭实裁首执取左下片。可按原单号查实裁，或原样重投原表单领取同一首执。
6. 从取片页试装。窗口采用片内坐标 `[1,3) × [1,3)`，四边留量各 1 mm，顺时针朝向 0°，纸纹沿 y。合格后固定成件。
7. 签存该成件并按交班号续查。成件出处依次列横裁和下片竖裁。上片及其余尚未交班的实物片单独列在当前余片中。

坐标从原幅左上起算，x 向右，y 向下。矩形采用整数毫米和半开区间，刀程端点取实物边界。竖刀的两张子片先左后右，横刀先上后下。刀线到边或越界无法落刀。纸片身份在场内唯一，父片分裂后可查出处，但不能继续落刀或交付。试装窗口使用旋转之后的片内坐标。90° 和 270° 交换纸纹轴，180° 保持纸纹轴。图框必须完整露出，窗口各边外扩后的边界也必须在片内。

## HTTP 接口

浏览器原生表单按 `application/x-www-form-urlencoded` 提交。记录号为正整数。各查询的 `id` 参数表示该入口对应的业务记录号。

| 操作 | 方法和路径 | 表单或查询参数 |
| --- | --- | --- |
| 登记及查草稿 | `POST /proofs/register` · `GET /draft` | 登记 `paper,width,height,grain` 加矩形及留量，查草稿传 `paper` |
| 修订及冻结 | `POST /proofs/revise` · `POST /proofs/freeze` | 均传 `paper`，修订同时传矩形及留量 |
| 打开样张和刀台 | `GET /proof` | `id` |
| 领确认单 | `POST /orders/issue` | `paper,piece_id,axis,mm` |
| 提交确认单 | `POST /orders/submit` | 确认页原表单含 `order_id,paper,piece_id,axis,mm,x0,y0,x1,y1` |
| 查原单 | `GET /orders/result` | `id` |
| 现场裁切 | `POST /bench/cut` | `paper,piece_id,axis,mm` |
| 查首执及取片 | `GET /bench/receipt` · `POST /bench/pickup` · `GET /pickup` | 查询传 `id`，取片传 `cut_id,piece_id` |
| 试装与查试装 | `POST /mount/trial` · `GET /trial` | 试装传 `pickup_id,orientation,grain` 加矩形及留量，查询传 `id` |
| 固定及查成件 | `POST /mount/fix` · `GET /mount` | 固定传 `trial_id`，查询传 `id` |
| 签存及查交班 | `POST /handoff/seal` · `GET /handoff` | 签存传按顺序排列、逗号分隔的 `mount_ids`，查询传 `id` |

矩形字段为 `left,top,right,bottom`，留量字段为 `margin_left,margin_top,margin_right,margin_bottom`。冻结超界、现场刀线无效、取片冲突及不合格试装的固定请求返回 400。未知查询记录返回 404。原裁单范围已变或同号改选返回 409。差异页上的候选按钮会签发新的确认单。相邻纸片的实裁不影响有效原单。原单一旦有实裁，复领从已提交首执取得实际实体、刀程和子片。签存按清单顺序固定成件与根到叶的首执出处，余片始终从当前状态读取。

Python 调用者可用 `proof.intake.connect` 打开 SQLite 连接，再调用 `desk.web.initialize_workroom`。对应业务入口为 `proof.revisions.freeze_proof`、`desk.orders.issue_order` 和 `submit_order`、`bench.cuts.cut_at_bench`、`bench.pickup.take_piece`、`mount.assembly.save_trial`、`mount.release.fix_mount`、`handoff.seal.seal_handoff` 和 `handoff.readback.read_handoff`。网页裁单的授权交接由裁单入口向刀台提交已核对的确认。持久化与事务由各业务入口管理。
