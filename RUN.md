# 运行说明（当前版本）

> **唯一入口是 `run.py`，端口 8000，前端已构建在 `static/spa/`。**  
> 根目录的 `zhanshizhan.py`、`templates/`、`static/MYjs/` 是旧版单体留档，**不要启动**。

## 1. 环境

| 组件 | 要求 |
| --- | --- |
| Python | 3.11 或更高（本项目在 3.14 上实际运行过；3.11 未在本机复测） |
| 上传上限 | 默认 200MB，可用 `MAX_UPLOAD_MB` 调整 |
| MySQL | 8.0+ |
| Node.js | 18+，**仅重新构建前端时需要** |

## 2. 五步启动

```powershell
cd <项目根目录>
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
mysql -uroot -p -e "CREATE DATABASE IF NOT EXISTS userdb CHARSET utf8mb4"
$env:DB_PASSWORD = "你的MySQL口令"
.\.venv\Scripts\python.exe run.py
```

打开 <http://127.0.0.1:8000/>；健康检查 <http://127.0.0.1:8000/api/health>。

- 首次启动会幂等建表，共 17 张表（含 `appeals` 申诉表；老库自动补列）。
- 也可以复制 `.env.example` 为 `.env` 再填值（`.env` 已在 `.gitignore`，不要提交）。
- `DB_PASSWORD` 可以为空（本地 MySQL 空口令也可连）；连不上时以 degraded 启动，`/api/health` 会返回 503。
- 若启动时 MySQL 不可用，之后 MySQL 恢复，`/api/health` 会（限频）重试建表；仍不可用再检查日志。

### 灌入演示账号

```powershell
.\.venv\Scripts\python.exe tools\db_tool.py seed
```

| 用户名 | 密码 | 角色 |
| --- | --- | --- |
| `demo` | `123456` | 审核员 |
| `lin` | `123456` | 普通用户 |
| `chen` | `123456` | 普通用户 |

> `seed` 会生成 **6 条浏览器可播的 H.264 合成演示视频**（`libx264 / yuv420p / faststart`，`uploads/demo_seed/*.mp4`，由 `imageio-ffmpeg` / 系统 `ffmpeg` 转码）与 1 条被拒示例「广告营销示例（可体验申诉）」（作者 `lin`），不是真实校园素材。
> 演示申诉：用 `lin` 登录「我的投稿」→ 对被拒示例提交申诉；用 `demo` 登录审核台 → 处理申诉。
> 演示口令仅限本地，公网展示前务必改密码并保持 `DEBUG=0`。

## 3. 前端

```powershell
cd web
npm ci
npm run dev      # http://127.0.0.1:5173，自动代理 /api 到 8000
npm run build    # 生产构建输出到 ../static/spa，由 Flask 托管
```

仓库里的 `static/spa/` 是当前源码的构建产物，可直接使用。

## 4. AI 审核（可选）

无 `AI_API_KEY`：服务仍可启动，AI 审核走规则/演示降级，**不会自动放行**（无证据转人工）。

启用真实多模态审核：在 `.env` 或环境变量中配置 OpenAI 兼容端点与**多模态模型**。

```bash
AI_API_KEY=你的密钥
AI_BASE_URL=https://open.bigmodel.cn/api/paas/v4
AI_MODEL=glm-4-flash
AI_VISION_MODEL=glm-4v-flash
```

- `AI_VISION_MODEL` 必须显式填写，留空则不启用视觉（不会回退去调用文本模型）。
- OCR / CLIP 是可选重型依赖，见 `README.md` 第七节；首次 EasyOCR 会联网下载模型。
- 本机未完成真实 VLM/OCR 链路测试，配置真实密钥后请先完整走一遍「上传 → 审核 → 查看时间轴」。

## 5. 审核流程（当前实现）

1. 上传后视频处于 `pending`，不会出现在公开列表/搜索/个人主页；作者也不能把它改成 `visible`。
2. 整片或切片审核：`pass` → `visible`；`reject` → `rejected`；`manual` → 留在人工审核台。
3. 审核员在审核台通过后只切换状态、保留原 URL，不再搬文件或重写路径；拒绝会同步写 `video_records.audit_result=rejected`。
4. 被拒作者可在「我的投稿」提交申诉；审核员在审核台受理通过（恢复 `visible` 并写入判例）或驳回。
5. 审核员申请：注册满 `AUDITOR_APPLY_MIN_DAYS`（默认 30）天后可在「我的投稿/审核台」申请；现有审核员在审核台审批。`ALLOW_SELF_AUDITOR=1` 仅用于本地演示。
6. 审核报告（结论/理由/证据/切片时间轴）存 `audit_runs.evidence`，`GET /api/videos/<id>` 的 `audit` 字段或 `GET /api/videos/<id>/audit` 可回看。

## 6. 测试（实际口径）

完整命令见 `README.md` 第九节。无数据库即可跑：

```powershell
.\.venv\Scripts\python.exe tests\test_api_contract.py          # 31
.\.venv\Scripts\python.exe tests\test_audit_rules.py           # 11
.\.venv\Scripts\python.exe tests\test_fix_regressions.py      # 12
.\.venv\Scripts\python.exe tests\test_visibility_regressions.py # 17
.\.venv\Scripts\python.exe tests\test_workflow_contract.py    # 27
# AI/RAG 102 项：test_rag 23 + test_ai_llm 17 + test_ai_prompt 24 + test_ai_vision_coverage 24
.\.venv\Scripts\python.exe tests\test_rag.py
.\.venv\Scripts\python.exe tests\test_ai_llm.py
.\.venv\Scripts\python.exe tests\test_ai_prompt.py
.\.venv\Scripts\python.exe tests\test_ai_vision_coverage.py
.\.venv\Scripts\python.exe tools\make_test_videos.py
.\.venv\Scripts\python.exe tests\test_segment.py              # 23
```

新架构离线回归现共 186 项（第二轮扩展后）；加切片共 209 项；旧版 47 项另计。`tools/e2e_check.py` 需真实 MySQL + seed 生成的样片，已在临时库上实测 25/25。
完整命令与数字见 `README.md` 第九节。

## 7. 常见问题

- `数据库暂不可用`：先确认 MySQL 服务、库存在、`DB_PASSWORD` 已设置且正确；看 `/api/health`。
- 访问 `/` 是 JSON 提示「前端尚未构建」：`static/spa/index.html` 缺失；执行 `cd web; npm run build`。
- 不要使用旧文档中的 5000 端口、`/index`、`/healthz` 或 `python zhanshizhan.py`。
- 演示前：`demo/123456` 仅本地；公网部署请改口令、设独立 `SECRET_KEY`、保持 `DEBUG=0`，HTTPS 下设 `SESSION_COOKIE_SECURE=1`。
- 旧版 `zhanshizhan.py` 可能生成 `.secret_key` / `__pycache__`，不要提交这些运行产物。
