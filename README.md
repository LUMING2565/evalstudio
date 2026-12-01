# EvalStudio

**LLM Benchmark & Evaluation Platform** · 中文大模型评测工作台

EvalStudio 将 Benchmark 版本管理、模型批量评测、人工复核、Bad Case 分析和报告汇总放在同一条工作流。项目面向模型评测及数据运营作品集，结果和图表均由实际运行或持久化记录计算。

**在线 Demo：[打开 EvalStudio](https://luming2565-evalstudio.streamlit.app/)**  
**GitHub：[LUMING2565/evalstudio](https://github.com/LUMING2565/evalstudio)**

> 所有内置样本、模型回答和评分均为人工构造或 Mock 模拟，仅用于演示产品流程，不能用于宣称真实模型性能。Mock 可利用参考答案生成模拟结果。

## 功能与演示

- Dashboard 汇总数据库中的数据量、任务、评分和 Bad Case，并提供趋势图与题型雷达图。
- 导入 CSV、JSONL、XLSX，进行字段、空值和重复 ID 检查。数据集修改产生新版本，旧任务继续引用原版本。
- 模型配置支持 Mock 和 OpenAI-compatible；任务记录数据集、Prompt、模型配置快照、运行状态和耗时。
- 自动评测支持 Rule-based、LLM-as-a-Judge 和 Pairwise；区分模型失败、Judge 失败与低分。
- 人工评测保存多维评分、评语；Pairwise 人工比较随机匿名呈现并记录映射。
- Bad Case 可分类、记录严重程度及改进建议，并标记回归；报告支持 CSV、Excel 和 Markdown 导出。

公开 Demo 默认无须注册或密钥。首次进入自动生成 100 条测试题、三个 Mock 模型、规则与 Pairwise 示例任务、五条人工评分和五条不同分类的 Bad Case；可以查看数据、模型及历史结果，在当前会话创建 Mock 任务、运行评测、保存人工评分及生成报告。**访客工作区是独立的临时内存数据库，不是共享的公共数据库。刷新、断线、重启或休眠后会话数据可能丢失；请及时下载报告，勿输入隐私或敏感资料。** 公开模式仅允许 Mock，数据集和模型配置只读。

公开模式对单会话设置资源限额：最多 12 个任务（含演示任务）、100 条人工评测、100 条 Bad Case；相关文本字段最长 1000 字符。这些限制不等于全站速率限制或身份认证；若需要面向不受限流量的长期公开服务，应在托管层配置资源与访问控制，监控内存、并发和异常流量。

## 截图

![EvalStudio 工作台](docs/screenshots/dashboard.jpg)

也可以运行应用后在 Windows 使用 `Win + Shift + S`，或在浏览器使用开发者工具截图。截图请勿包含真实密钥或私人数据。

## 数据结构与评测流程

Benchmark 的列：`sample_id`, `category`, `question`, `reference_answer`, `rubrics`, `difficulty`, `tags`, `split`。除 `tags` 外均不可为空；`sample_id` 在同一版本内唯一。示例数据见 `data/demo_benchmark.csv`；CSV 使用 UTF-8。完整业务路径：**数据集及版本 → 模型与 Prompt → 创建任务 → 生成回答 → 自动评分 → 人工复核 → Bad Case → 导出报告**。

**Rule-based** 对参考答案与输出做大小写折叠并去除空白后精确匹配，匹配计 100 分，不匹配计 0 分；只适用于固定答案。**LLM-as-a-Judge** 将问题、参考答案、Rubrics 和回答发给 Judge，请其返回 `score`（0–100）及 `reason` 的 JSON。**Pairwise** 比较两个回答，输出 `winner`（A/B/tie）和 `reason`；自动比较按任务中所选顺序呈现，可能存在位置偏差。

空响应或模型请求异常记录为模型失败；非法 JSON 或 Judge 请求失败记录为 Judge 失败；两者都不进入平均分。Pairwise 胜率以有效比较为分母，包含平局。自动评分只对成功且存在数字分数的结果汇总。人工准确性、完整性、指令遵循使用 0–5 分，单独保存，不自动并入自动得分。**标注者间一致性指标尚未实现**；请在外部分析多名标注者结果。

## 技术架构

Streamlit → Pydantic 数据校验与评测服务 → SQLAlchemy → SQLite。核心表：`datasets`、`dataset_versions`、`benchmark_samples`、`model_configs`、`evaluation_tasks`、`model_responses`、`judge_results`、`human_reviews`、`bad_cases`、`prompt_versions`。公开会话各自使用临时 SQLite；本地模式默认文件为 `data/evalstudio.db`。部署容器的本地磁盘不保证持久化，公开模式不依赖持久化文件。

当前实际存储实现为 SQLite，**PostgreSQL 连接、迁移和并发事务适配尚未实现**。生产服务应先实现迁移、持久化存储和认证，不应将本地模式直接暴露公网。

## 本地安装与运行

建议 Python 3.12。Windows PowerShell：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

macOS / Linux：

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

默认打开 Public Demo。若在可信的本地机器上体验持久化数据库和真实 API，启动前设置 `EVALSTUDIO_MODE=local`；本地模式没有身份认证，**不要将其直接暴露到公网**。本地数据库路径默认 `data/evalstudio.db`，可以用 `EVALSTUDIO_DB` 指定 SQLite 文件路径。项目不自动加载 `.env`。运行测试：`python -m pytest -q`。

```powershell
$env:EVALSTUDIO_MODE = 'local'
.\.venv\Scripts\python.exe -m streamlit run app.py
```

## 真实 API 配置（仅可信本地模式）

在启动进程的终端设置密钥，切勿提交到 Git 或在 Public Demo 输入：

```powershell
$env:EVALSTUDIO_MODE = 'local'
$env:MY_LLM_API_KEY = '替换为自己的密钥'
.\.venv\Scripts\python.exe -m streamlit run app.py
```

模型管理中新增 `OpenAI-compatible`，填写模型名称、`model_id`、服务商提供的 `base_url`（通常以 `/v1` 结尾）、环境变量名 `MY_LLM_API_KEY`、temperature、max_tokens 和 timeout。测试连接后保存。请求发送至 `{base_url}/chat/completions`；密钥仅从环境变量读取，不保存进数据库。请自行确认服务条款和费用。Public Demo 不需要 Secrets，部署时不要配置真实 API Key。不要将 `EVALSTUDIO_MODE=local` 用于未受保护的在线 Demo。

## GitHub 发布教程（手动操作）

1. 检查代码、依赖、截图以及公开演示数据的版权和隐私；确认 `.env`、数据库、工作目录、真实密钥没有被纳入版本控制。`git status --short` 可检查待提交文件。
2. 在 GitHub 手动创建名为 `evalstudio` 的仓库。请选择符合你意愿的可见性，并确保仓库的许可和隐私设置合适。
3. 在本项目目录执行 `git init`、`git add .`，再次执行 `git status --short` 审查内容，然后 `git commit -m "Initial EvalStudio demo"`。
4. 按 GitHub 新仓库页面提供的指令添加自己的 remote、推送分支。若目录已经是 Git 仓库，请先检查现有 remote，不要盲目覆盖。

以上操作不会由本项目自动执行。公开仓库后请再次核查提交历史中没有泄露的密钥或数据。

## Streamlit Community Cloud 部署（手动操作）

1. 使用自己的账号登录 [Streamlit Community Cloud](https://share.streamlit.io/) 并连接 GitHub，确保账户有仓库访问权限。
2. 选择 **Create app**，选择已有仓库、分支与入口文件 `app.py`。根目录的 `requirements.txt` 将声明依赖。
3. 在 Advanced settings 选择 Python 3.12。Public Demo 无须填写 Secrets，保持默认 public 模式。按需选择可用的 App URL。
4. 点击 Deploy，查看构建日志。部署成功后，用无痕浏览器访问实际生成的 HTTPS 地址，完成下方检查；只有验证成功后再把真实链接写入 README 和简历。

操作界面与选项可能变化，以 [官方部署文档](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy) 和 [依赖配置文档](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/app-dependencies) 为准。Cloud 上的文件系统不是永久数据库，应用可能休眠或重新部署；不要依赖本地 SQLite 长期保存。使用 Python 3.12 与本地测试环境一致。部署 Python 版本通常需要在创建应用时选定。

## Docker

```bash
docker build -t evalstudio .
docker run --rm -p 8501:8501 evalstudio
```

打开 `http://localhost:8501`。默认以 Public Demo 模式运行，容器不带真实密钥或本地数据库。容器内文件同样不应被视为长期持久存储。仓库现阶段未提供容器编排、TLS 终止或线上生产配置。

## 上线前检查清单

- [ ] 公共访问无需登录或 API Key，首页清楚标明 Demo；三种评测、人工复核与报告下载可用。
- [ ] 不同浏览器会话的操作互不影响；刷新或重启后临时数据重置，页面告知访客不要输入敏感数据。
- [ ] 模型配置仅 Mock；公共访客无法提交密钥、调用外部 API 或改动基础数据。
- [ ] 演示数据来源清晰，图表由记录计算，失败评分不计零分。
- [ ] 仓库和构建日志没有密钥、`.env`、私人数据库或内部数据；依赖安装、冷启动、内存及并发在目标平台可接受。
- [ ] 用实际 Cloud HTTPS 地址完成一次端到端验收，再将该地址放入简历。

## 当前边界与 Roadmap

- 任务同步执行；没有后台队列、自动重试、断点续跑或分布式并发。请求会受超时参数约束，但尚无全站配额服务。
- 无账号、权限体系、跨重启持久化、PostgreSQL 支持或托管部署保证。
- 自动 Pairwise 未随机化顺序；Judge 使用 JSON 提示，无法保证兼容服务遵循格式。回归集目前仅支持标记和导出。
- 版本对比为任务级并列汇总，不自动对齐样本或计算统计显著性；Markdown 为摘要，详细结果以 CSV 或 Excel 为准。
- 后续可实现标注者一致性分析、任务队列、对抗位置偏差、回归任务自动化，以及受保护的持久化部署。
