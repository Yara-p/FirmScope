# FirmScope — 财报研究 App

完整项目说明见 `docs/SPEC.md`（开工前先通读）。公开版构建与本机版的区别见 README.md。个人学习笔记只在本机保存。

## 项目目标与定位

- 个人使用的美股研究工具，服务中长线股票投资，也覆盖公司债。
- 以 SEC 10-K / 10-Q 为基础数据；界面只展示结构化信息，不显示财报原文，每条信息带 SEC 原始申报链接。
- 同时是学习工具：每个术语和指标都能解释“是什么、高低意味着什么、这家公司怎么样”。
- 单用户：不做用户系统、权限、多租户、公网部署。

## 核心原则（所有代码都必须遵守）

1. 数字来自结构化数据（XBRL 或指定数据源），文字理解交给 LLM，两者不混用。LLM 读出的数字绝不作为最终值。
2. LLM 每条输出都要可追溯：保存原文段落和出处（accession number、Item、段落位置）。
3. 能用规则和本地数据完成的，不调用 LLM（指标计算、百分位、红旗、术语定义）。
4. 能缓存的全部缓存；每份申报只处理一次。
5. 不编造数据：缺数据显示“暂无数据”和原因；代码、测试、种子数据中不放虚构财务数字。
6. 口径显式：每个指标带公式、期间（FY / 单季 / TTM）、GAAP 或调整后、股数口径。
7. 阈值可配置（`config/thresholds.yaml`），按行业覆盖，优先展示同行百分位。
8. 密钥只放在 `backend/.env`，前端永远拿不到。

## 技术栈

- 后端：Python 3.11+、FastAPI、SQLAlchemy 2 + Alembic、SQLite；SEC 数据用 `edgartools` + data.sec.gov。
- 前端：React + TypeScript（Vite）、Tailwind CSS、Recharts。
- LLM：Claude API 为主，Ollama 可选；按任务路由见 `config/llm_routing.yaml`。

## 常用命令

```powershell
# 后端（在 backend/ 下）
.venv\Scripts\python -m pytest
.venv\Scripts\python -m alembic upgrade head
.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
.venv\Scripts\python -m app.pipeline.run MSFT                # 下载 → 标准化 → 指标入库
.venv\Scripts\python scripts/verification_report.py MSFT   # 生成 docs/verification 核对清单
.venv\Scripts\python scripts/make_fixture.py MSFT AAPL     # 从缓存重建测试夹具（真实数据）

# 本机一键运行（仓库根；必要时构建前端，单进程 0.0.0.0:8000，仅本机/私有网络，见 docs/本机部署.md）
.\start.ps1
powershell -File scripts\create-shortcut.ps1   # 创建桌面快捷方式

# 发给朋友（每人装在自己电脑、用自己的 Claude 订阅；说明见 docs/朋友安装说明.md）
backend\.venv\Scripts\python scripts\make_release.py   # 生成 release/ 下 Windows / Mac 压缩包（扫描密钥和个人数据）
# Mac 上：bash make-mac-dmg.sh FirmScope-mac-<日期>.zip   # 转成不签名的 dmg

# 前端（在 frontend/ 下）
npm run dev      # http://localhost:5173，/api 代理到 8000
npm run build
```

## 工作方式

- 严格按 `docs/SPEC.md` 第 14 节阶段推进；每阶段开始前列计划，结束后总结完成内容和待确认问题，停下来等验收。
- 需要用户决定的事（数据源取舍、口径选择、超出说明范围的设计）先问，不要自行假设。
- 不确定 API 当前用法或限制时先查官方文档，不凭记忆写。
- 写代码同时写测试；改动数据口径时同步更新指标元数据和测试。
- 所有密钥放在 `.env`，并确保被 `.gitignore` 排除。
