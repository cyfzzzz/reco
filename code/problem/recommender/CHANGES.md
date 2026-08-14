# 推荐系统修改报告

> 修改日期：2026-05-10
> 修改范围：Bug 修复 + CF 分数归一化 + Markdown 渲染 + AI 助教功能

---

## 一、Bug 修复

### 1.1 【严重】collaborative_recommend 双重 N+1 查询 → 单次批量查询

**文件**：`recommender/collaborative.py`

**问题**：
- 原代码对每个候选用户单独查询 SendList（假设 100 个用户 = 100 次 DB 查询）
- 对 top-K 邻居又重复查询一次相同数据

**修复**：
- 新增 `_batch_load_user_records(user_ids)` 函数，一次查询批量加载所有候选用户的 SendList 记录
- 邻居记录复用第一次批量查询的结果，不再二次查询
- 查询次数从 `O(n)` 降到 `O(1)`

**关键代码位置**：`_batch_load_user_records()` 第 84-94 行，`collaborative_recommend()` 第 97-183 行

---

### 1.2 【中等】cold_start_recommend 全量加载题目

**文件**：`recommender/cold_start.py`

**问题**：`models.ProblemData.objects.exclude(ID__in=touched_problem_ids)` 一次性加载整张 ProblemData 表到内存，题库上万时直接爆内存。

**修复**：加 `.filter(Rating__gte=user_rating-500, Rating__lte=user_rating+500)` 预过滤，限制 rating 范围后再 Python 处理。

**关键代码位置**：第 19-22 行

---

### 1.3 【小】get_recent_tags 无时间记录排序异常

**文件**：`recommender/collaborative.py`

**问题**：原代码 `last_ac_time or last_submit_time or timezone.now()` 会导致无时间记录的题排到"最近"，污染 recent tags。

**修复**：改成 `timezone.datetime.min`（0001-01-01）作为 fallback，无时间记录的题自然排到末尾。

**关键代码位置**：`get_recent_tags()` 第 47-54 行

---

### 1.4 删除未使用函数

**文件**：`recommender/utils.py`

删除 `get_solved_problem_ids()`（已确认无任何调用方）。

---

## 二、CF 分数归一化（算法改进）

### 2.1 问题

原 CF 分数 `s_cf` 是邻居相似度的原始累加和，取值范围无上限（如 1.8、2.5 等），而 `s_rating`、`s_kg`、`s_time` 都在 [0, 1] 范围。最终公式 `0.6*s_cf + 0.2*s_rating + 0.1*s_kg + 0.1*s_time` 中 CF 分实际权重远超 60%。

### 2.2 修复

**文件**：`recommender/collaborative.py`

```python
total_sim = sum(sim for _, sim, _ in neighbors)
# ... 累加各邻居的相似度 ...
if total_sim > 0:
    for pid in cf_scores:
        cf_scores[pid] /= total_sim
```

除以邻居总相似度，使 `s_cf ∈ [0, 1]`，1.0 表示所有邻居都 AC 过该题。

**关键代码位置**：第 137-147 行

### 2.3 文档同步

**文件**：`recommender/README.md`

- 第 0 节：补充 "CF 分数（已归一化）" 说明
- 第 4.5 节：更新 CF 分数公式和归一化示例
- 第 6 节：新增 "CF 分数归一化" 行到一致性清单
- 第 8 节：更新公式汇总，加入 `total_sim` 除数

---

## 三、AI 助教功能

### 3.1 功能概述

新增"AI助教"模块，包含三个核心能力：
1. **推荐理由解释**：LLM 分析每道推荐题目为何适合该用户
2. **学习路径规划**：LLM 生成 4-6 周个性化学习路径
3. **Markdown 服务端渲染**：LLM 输出的 Markdown 在服务端转为 HTML，前端直接展示

### 3.2 新增文件

| 文件 | 说明 |
|---|---|
| `recommender/ai_assistant.py` | AI 核心模块（LLM 调用 + Markdown 渲染） |
| `templates/ai_assistant.html` | AI 助教前端页面 |

### 3.3 修改文件

| 文件 | 变更 |
|---|---|
| `recommender/config.py` | 新增 `LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL` 配置项 |
| `recommender/collaborative.py` | CF 分数归一化；批量查询优化；排序修复 |
| `recommender/cold_start.py` | rating 范围预过滤 |
| `recommender/utils.py` | 删除未使用的 `get_solved_problem_ids` |
| `recommender/README.md` | CF 归一化描述更新 |
| `problem/views.py` | 新增 `ai_assistant_page` 和 `api_ai_assistant` 视图 |
| `problemRecommend/urls.py` | 新增 `/ai_assistant/` 和 `/api/ai/assistant/` 路由 |
| `templates/index.html` | 侧边栏"题目推荐"下新增"AI助教"菜单项 |

### 3.4 Markdown 渲染

**文件**：`recommender/ai_assistant.py`

纯 Python 实现 `markdown_to_html()` 函数，无外部依赖：
- 支持 `#~####` 标题、`**粗体**`、`*斜体*`、`` `代码` ``
- 支持 `- ` 无序列表、`1. ` 有序列表
- 支持 ` ```代码块``` `
- 支持段落自动换行

渲染在服务端完成，前端直接 `.html()` 注入，避免手写正则匹配不全的问题。

### 3.5 前端交互

1. 侧边栏 → 题目推荐 → AI助教
2. 点击「开始 AI 分析」，发起 GET `/api/ai/assistant/`
3. 后端调用推荐引擎 + LLM，返回渲染好的 HTML
4. 前端左右两栏展示：推荐理由 | 学习路径

### 3.6 API 配置

在 `recommender/config.py` 中设置：
```python
LLM_API_KEY = "sk-xxxxxxxx"     # 填写你的 API Key
LLM_BASE_URL = "https://api.deepseek.com"
LLM_MODEL = "deepseek-chat"
```
兼容所有 OpenAI 格式的 API。未配置 Key 时返回友好错误提示。

---

## 四、算法与 README 一致性校验

逐项对照 README 第 6 节清单，**全部一致**：

| README 描述 | 代码位置 | 状态 |
|---|---|---|
| 统一入口 `recommend_for_user()` | `engine.py:7-26` | ✅ |
| 冷启动 KG-ColdStart | `cold_start.py` | ✅ |
| 数据充足后 Vector-CF-KG-Time | `collaborative.py` | ✅ |
| tag 维度 + rating bucket 维度 | `vectorizer.py:70-74` | ✅ |
| 时间衰减 half-life 60天 | `vectorizer.py:44` | ✅ |
| rating 粗筛≤400 + 余弦相似度 top10 | `collaborative.py` | ✅ |
| 冷启动: 0.5×tag + 0.3×rating + 0.2×KG | `cold_start.py:36` | ✅ |
| CF 重排序: 0.6×CF + 0.2×rating + 0.1×KG + 0.1×time | `collaborative.py:168` | ✅ |
| CF 分数归一化 s_cf ∈ [0,1] | `collaborative.py:137-147` | ✅ |
| KG 扩展 original/related/prerequisite | `kg.py:81-93` | ✅ |
| time_review_score 遗忘补偿 | `collaborative.py:27-43` | ✅ |

---

## 五、致命 Bug 复查结论

| 检查项 | 结果 |
|---|---|
| Django ORM 查询性能 | ✅ 已修复 N+1，1 次批量查询 |
| 内存溢出 | ✅ cold_start 已加 rating 范围过滤 |
| 时间排序 | ✅ 已修复 fallback 逻辑 |
| CF 分数量纲不一致 | ✅ 已归一化到 [0,1] |
| XSS 安全 | ✅ Markdown 渲染前做了 HTML 转义 |
| API 鉴权 | ✅ AI 接口和页面均校验 session |
| 异常处理 | ✅ LLM 超时/连接错误有友好提示 |
| 数据库字段 | ✅ ForeignKey 引用、字段名均正确 |

**结论**：无影响使用的致命 Bug。

---

## 六、进一步改进建议

### 6.1 工程方向
- 推荐结果缓存（避免短时间内重复计算）
- `ProblemData.Rating` 加 DB 索引

### 6.2 AI 方向（比赛加分）
- Embedding 替代手工向量：用 LLM Embedding 编码题目语义
- LLM 自动构建知识图谱：扩充当前 18 个标签的 KG
- 多轮对话教练模式：用户反馈"太简单/太难"，AI 动态调整推荐

---

## 七、AI 助教按题目推荐理由

> 修改日期：2026-05-10
> 修改范围：AI 助教 API 新增结构化逐题推荐理由 + 无状态访问支持

### 7.1 功能概述

Hydro 前端需要在每道推荐题目的卡片下方展示被推荐理由，因此 AI 助教新增按题目拆分的结构化推荐理由。

### 7.2 新增函数

**文件**：`recommender/ai_assistant.py`

| 函数 | 说明 |
|---|---|
| `generate_per_problem_reasons()`（第 272-316 行） | 调用 LLM 生成 JSON 格式的逐题推荐理由，每道题返回 `{ID, title, reason}` |
| `_parse_per_problem_json()`（第 319-356 行） | 解析 LLM 返回的 JSON 数组，兼容 ```` ```json ```` 包裹、多余文字等常见 LLM 输出格式 |

### 7.3 修改函数

**文件**：`recommender/ai_assistant.py`

| 函数 | 变更 |
|---|---|
| `get_ai_assistant_data()` | 新增调用 `generate_per_problem_reasons()`，返回数据中增加 `per_problem_reasons` 和 `per_problem_reasons_error` 字段 |

**文件**：`problem/views.py`

| 函数 | 变更 |
|---|---|
| `api_ai_assistant()` | 1. 支持无状态访问：Session 缺失时从 POST body 读取 `user_id`（方便 Hydro 调用）2. 返回值新增 `per_problem_reasons` 和 `per_problem_reasons_error` |

### 7.4 API 响应新增字段

`POST /api/ai/assistant/` 返回值新增：

```json
{
  "per_problem_reasons": [
    {"ID": "2009C", "title": "The Legend of Freya the Frog", "reason": "这道题考查基础实现和数学思维，难度适中，适合巩固当前水平。"},
    ...
  ],
  "per_problem_reasons_error": null
}
```

- `per_problem_reasons`: 成功时返回列表（每道题目一条理由），失败时返回 `null`
- `per_problem_reasons_error`: 成功时返回 `null`，失败时返回错误描述字符串
- **向后兼容**：旧版调用方忽略未知字段即可

### 7.5 Hydro 调用方式

Hydro 可通过 POST 传入 `user_id`（无需 Session）：

```bash
curl -X POST http://reco-host/api/ai/assistant/ \
  -H "Content-Type: application/json" \
  -d '{"user_id": "h5d41402abc"}'
```

响应中的 `per_problem_reasons` 数组可直接映射到 Hydro 前端的题目卡片下方。

### 7.6 LLM JSON 解析鲁棒性

`_parse_per_problem_json()` 处理以下 LLM 常见输出格式：
- 纯 JSON 数组：`[{"ID": "...", "reason": "..."}]`
- 带 ```` ```json ```` 包裹的 JSON
- JSON 前后有额外文字说明
- 字段缺失或类型不匹配的跳过处理（不会中断整个解析）
