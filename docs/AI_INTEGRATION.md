# 智能助手接入指南

## 启用与授权

1. 更新依赖并重启 FastAPI 服务。启动时自动为 users.db 添加 api_keys、api_calls，为 bills.db 添加 expense_requests，并补齐缺失的结算状态列。升级前请备份两个数据库，恢复时保持配套。
2. 打开「账户管理 → 智能助手接入」。建议先只选读取和统计，确认连接后再为需要记账的助手创建带新增、修改权限的密钥。修改需要同时读取记录版本。整个系统共用一个账本。
3. 创建密钥后立即存入安全凭据管理器。服务端只保存摘要。每个助手使用单独的密钥，有效期 1 至 365 天，默认 90 天。可在账户页停用、启用或永久撤销，查看最近十次调用。账号权限降低会立即限制后续请求。
4. 云端助手需要能访问服务的 HTTPS 地址。仅对外提供 /api/v1/ 即可。反向代理应保留路径、Host、Authorization、Idempotency-Key 和 If-Match，并正确传递协议。避免在代理日志中记录凭据和查询内容。不要把默认密码的管理页面暴露在公网。

## Meta Muse

在实际服务域名下点击「复制 Muse 接入提示词」，发给 Muse 创建 Custom Connector。提示词不包含密钥。只在安全凭据输入界面配置密钥，不要粘贴到聊天、URL 或提示词里。若 Muse 无法自动读取文档，请提供 OpenAPI 地址和下面的操作说明。若客户端不能保存凭据或设置必需的请求头，请先保持只读。

先检查 GET /me 的 scopes，再用 GET /expenses?limit=1 验证授权。需要验证写入时使用测试账本。当前实现采用标准 HTTP，尚未在 Muse 账号内联调。未提供 MCP 服务。

## HTTP 约定

基础路径为 /api/v1，公开的结构描述为 /api/v1/openapi.json。下表路径相对于基础路径。除结构描述外均使用请求头 `Authorization: Bearer <密钥>`。浏览器登录态与助手密钥各自独立。每个密钥每自然分钟最多 60 次请求。

| 请求 | 权限 | 结果 |
| --- | --- | --- |
| GET /me | 有效密钥 | 密钥编号与实际权限 |
| GET /expenses | expenses:read | total 及 data 数组，默认 20 条，最多 100 条 |
| GET /expenses/{item_id} | expenses:read | 单笔及 version |
| GET /categories、GET /accounts | expenses:read | 分类、账户列表 |
| GET /suggestions?q=咖啡 | expenses:read | 最多 8 组历史建议 |
| GET /expenses/summary | stats:read | 分交易类型的笔数与金额 |
| POST /expenses | expenses:create | 新记录的 data.id |
| PATCH /expenses/{item_id} | expenses:update | data.changes 中的修改前后值 |

列表和统计支持 start_date、end_date、keyword（品名、目标账户、备注）、category、account、merchant、type、status、min_amount、max_amount。日期和金额范围含边界。列表另支持 limit、offset 和 order（asc 或 desc）。日期按本地日历日传 YYYY-MM-DD。金额为正数，单位元，最多两位小数。EX 支出、IN 收入、AP 收回、AR 垫付、TR 转移。统计消费时指定 type=EX。VX 微信、AL 支付宝、BK 银行卡、TC 交通卡、HB 花呗。

### 新增

```http
POST /api/v1/expenses
Authorization: Bearer <密钥>
Content-Type: application/json
Idempotency-Key: 550e8400-e29b-41d4-a716-446655440000

{"date":"2026-12-15","category":"餐饮","name":"午餐","amount":32.50,"account":"VX"}
```

每笔新交易生成独立 UUID。同一密钥重试同一交易须保持请求编号和内容一致。同日、同品名、同金额、同支付账户、同类型会提示疑似重复，仅经用户确认后追加 ?confirm_duplicate=true。请求编号被不同内容占用时不能通过确认跳过。

### 修改

先唯一定位记录并读取 version。只提交变化字段。更新后重新读取才能获得新版本。

```http
PATCH /api/v1/expenses/1286
Authorization: Bearer <密钥>
Content-Type: application/json
If-Match: <读取时的 version>

{"amount":35}
```

401 检查密钥及有效期，403 检查授权和账号权限，404 记录不存在，409 需处理重复或请求编号冲突，412 请重新读取并确认，422 检查参数及必填请求头，429 等下一分钟再试。接口没有删除或批量修改操作。

写入后在后台更新全量及所涉月份的分析缓存。刷新失败时账单仍已入库，可从网页重新刷新，请勿重新记账。修改差异会进入系统操作日志。

## 本地验证

使用 Python 3.12，安装 requirements.txt 以及测试依赖 httpx 后运行以下命令。接口测试使用临时数据库和缓存目录。

```sh
python -m unittest discover -s tests
node --test tests/*.test.cjs
```
