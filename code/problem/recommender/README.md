# 0. 新算法详细说明

现在的算法主流程已经按照我们之前设想的算法在运行。
具体来说，源码层面已经满足这几个点：
```text
1. 前端推荐接口已经不再走旧的 problem_recommend / problem_recomm
2. get_recommend、api_recommend、api_hydro_recommend 都统一调用 recommend_for_user()
3. recommend_for_user() 会根据用户数量和当前用户 AC 题数切换算法
4. 冷启动走 KG-ColdStart
5. 数据足够后走 Vector-CF-KG-Time
6. 用户向量由 tag 维度 + rating bucket 维度组成
7. 向量构建时读取 last_ac_time / last_submit_time 做时间衰减
8. 协同过滤使用 rating 粗筛 + 用户向量余弦相似度
9. 候选题最后用 CF 分数（已归一化）、rating 匹配、知识图谱匹配、时间复习分重排序
```
注：CF 分数已通过除以邻居总相似度做归一化，保证 s_cf ∈ [0, 1]，与其他三个分数量纲一致。

下面是算法运行过程完整说明。


# 1. 数据来源阶段：Codeforces 行为同步

系统首先通过 Codeforces handle 调用 `user.status`，获取用户所有提交记录。
对每一条 submission，系统提取：
```text
contestId
index
verdict
creationTimeSeconds
```
然后把题目编号拼成：
```text
problem_id = contestId + index
```
例如：
```text
1527D
375D
600E
```
同步时按题目聚合统计四类信息：
```text
submission_count：该用户对这道题提交了几次
ac_count：该用户对这道题 AC 了几次
last_submit_time：这道题最近一次提交时间
last_ac_time：这道题最近一次 AC 时间
```
其中：
```text
last_submit_time = 该题所有提交中时间最大的 creationTimeSeconds
last_ac_time = 该题所有 OK 提交中时间最大的 creationTimeSeconds
```
然后写入 `accept_list / SendList`。
所以现在一条用户行为记录大概是：
```text
user_id = test_llc
problem_id = 1527D
submission_count = 4
ac_count = 1
last_submit_time = 2025-12-27
last_ac_time = 2025-12-27
```
这里为后面的用户画像、协同过滤、时间衰减提供数据基础。


# 2. 推荐入口阶段：统一入口 `recommend_for_user()`

现在推荐统一从：
```python
recommend_for_user(user_id)
```
进入
先读取当前用户：
```text
user = UserList.objects.get(user_id=user_id)
```
然后读取用户 rating：
```text
rating = user.rating
```
如果没有 rating，就默认：
```text
rating = 1500
```
接着统计两个量：
```text
total_users = 系统总用户数
solved_count = 当前用户 AC 过的题目数量
```
算法切换条件是：
```text
如果 total_users < 15 或 solved_count < 10：
    使用 KG-ColdStart

否则：
    使用 Vector-CF-KG-Time
```
源码里的阈值是：
```text
MIN_USERS_FOR_CF = 15
MIN_SOLVED_FOR_CF = 10
```
所以这个系统还是一个两阶段推荐系统：
```text
冷启动阶段：KG-ColdStart
数据充足阶段：Vector-CF-KG-Time
```


# 3. 第一阶段：KG-ColdStart 冷启动推荐

冷启动用于：
```text
新用户
做题记录少的用户
系统用户数还不够时
```
它不是原来那种选什么标签就随机推什么标签的题，而是：
```text
用户选择标签
→ 知识图谱扩展标签
→ 筛选候选题
→ 计算 tag / rating / KG 综合分
→ 排序推荐
```

## 3.1 获取用户选择标签

系统从 `UserExpect` 表中读取用户选择的标签：
```text
selected_tags = 用户选择的标签
```
例如用户选择：
```text
math
```
或者：
```text
dp, greedy
```

## 3.2 轻量知识图谱扩展标签

系统有一个轻量知识图谱 `TAG_RELATIONS`，里面定义了标签之间的关系。
例如：
```text
math relatedTo number theory / combinatorics / probabilities / geometry
dp relatedTo bitmasks / trees / combinatorics / greedy
greedy relatedTo implementation / sortings / constructive algorithms / two pointers
graphs relatedTo dfs and similar / trees / shortest paths / dsu
```
它会把用户标签扩展成三类：
```text
original：用户原始选择标签
related：相关标签
prerequisite：先修标签
```
例如用户选择：
```text
math
```
扩展后大致是：
```text
original = math
related = number theory, combinatorics, probabilities, geometry
prerequisite = implementation
```
这个知识图谱不是图数据库，而是一个 Python 字典。
它的作用就是：
```text
扩大冷启动候选范围
提高推荐解释性
避免只机械推荐用户原始标签
```


## 3.3 候选题过滤

系统先排除用户已经接触过的题：
```text
touched_problem_ids = 用户在 SendList 中出现过的题
```
排除的是所有出现过的题，不只是 AC 题。也就是说，如果用户手动标记过、提交过、同步过，这道题就不会再被推荐。
然后从 `ProblemData` 中取未接触过的题：
```text
候选题 = 所有未接触过的题目
```
如果用户有选择标签，则继续过滤：
```text
题目 tags 必须命中 用户原始标签 或 知识图谱扩展标签
```
例如用户选了 `math`，那么题目 tag 中包含：
```text
math
number theory
combinatorics
probabilities
geometry
implementation
```
这一类，才会进入候选集。
如果用户没有选择标签，则不做标签过滤，只按 rating 匹配。

## 3.4 冷启动打分

每个候选题计算三个分数：
```text
tag_score
rating_score
kg_score
```

### 3.4.1 标签匹配分 `tag_score`

公式是：
```text
tag_score = 用户原始标签与题目标签的交集数量 / 题目标签数量
```
也就是：
```text
tag_score = |T_user ∩ T_problem| / |T_problem|
```
例如：
```text
用户选择：math
题目标签：math, implementation
```
那么：
```text
tag_score = 1 / 2 = 0.5
```
如果题目标签是：
```text
math
```
那么：
```text
tag_score = 1 / 1 = 1.0
```

### 3.4.2 rating 匹配分 `rating_score`

源码中：
```text
RATING_MATCH_RANGE = 800
```
公式是：
```text
rating_score = max(0, 1 - |user_rating - problem_rating| / 800)
```
比如用户 rating 是 1406。
如果题目 rating 是 1400：
```text
rating_score = 1 - |1406 - 1400| / 800
             = 1 - 6 / 800
             = 0.9925
```
如果题目 rating 是 1800：
```text
rating_score = 1 - 394 / 800
             ≈ 0.5075
```
如果差距超过 800，分数就降到 0。
这个设计保证推荐题目难度不会偏离用户太远。

### 3.4.3 知识图谱匹配分 `kg_score`

知识图谱匹配分按题目标签逐个判断：
```text
如果题目标签命中 original：加 1.0
如果题目标签命中 related：加 0.6
如果题目标签命中 prerequisite：加 0.4
否则加 0
```
最后除以题目标签数量。
也就是：
```text
kg_score = 所有题目标签 KG 得分之和 / 题目标签数量
```
例如用户选择 `math`。
题目 A：
```text
Tags = math
```
那么：
```text
kg_score = 1.0
```
题目 B：
```text
Tags = number theory
```
`number theory` 是 `math` 的 related 标签：
```text
kg_score = 0.6
```
题目 C：
```text
Tags = implementation
```
`implementation` 是 `math` 的 prerequisite：
```text
kg_score = 0.4
```
题目 D：
```text
Tags = geometry, implementation
```
如果 geometry 是 related，implementation 是 prerequisite：
```text
kg_score = (0.6 + 0.4) / 2 = 0.5
```

## 3.5 冷启动最终分数

如果用户选择了标签，冷启动最终分数是：
```text
cold_score = 0.5 * tag_score
           + 0.3 * rating_score
           + 0.2 * kg_score
```
权重含义是：
```text
tag_score：50%，优先满足用户明确选择的方向
rating_score：30%，保证难度适配
kg_score：20%，利用知识图谱进行关系增强
```
如果用户没有选择标签，则直接退化为：
```text
cold_score = rating_score
```
因为没有标签偏好时，只能先按难度推荐。


## 3.6 冷启动排序与补足

所有候选题按：
```text
cold_score 从高到低
```
排序，取前 `top_n`，默认：
```text
DEFAULT_TOP_N = 9
```
如果候选不足 9 个，就 fallback 到：
```text
未接触题目
rating 在 user_rating ± 500 范围内
按 Solved 从高到低
```
这里保证了冷启动不会因为标签太少导致推荐为空。


# 4. 第二阶段：Vector-CF-KG-Time 协同过滤推荐

当满足：
```text
系统用户数 >= 15
当前用户 AC 题数 >= 10
```
系统切到协同过滤阶段。
这个阶段的逻辑是：
```text
rating 粗筛用户
→ 用户行为向量化
→ 余弦相似度找相似用户
→ 召回相似用户 AC 过的题
→ 用 CF / rating / KG / time 综合重排序
```

# 4.1 目标用户记录筛选

系统先取当前用户的 AC 记录：
```text
target_records = 当前用户 ac_count > 0 的 SendList 记录
```
并关联题目信息：
```text
select_related("problem")
```
当前主算法只把 AC 记录作为用户能力画像的强依据。
如果没有 AC 记录，无法构建有效向量，就 fallback 到 rating 推荐。

# 4.2 用户向量构建

系统把用户做题历史转成稀疏向量。
向量由两类维度组成：
```text
1. tag 维度
2. rating bucket 维度
```
例如
```text
tag:dfs and similar
tag:trees
tag:data structures
tag:math
bucket:R1400
bucket:R1800
bucket:R2400
```
我实际测出来的向量就类似这样：
```text
tag:dfs and similar = 0.5067
tag:trees = 0.4168
tag:data structures = 0.4142
tag:math = 0.2594
bucket:R2400 = 0.2540
bucket:R1800 = 0.0756
```
这说明系统已经识别出用户的训练方向偏向：
```text
dfs / trees / data structures / math
```
以及某些难度段。

## 4.2.1 rating bucket 怎么分

源码里定义的分桶是：
```text
800, 1000, 1200, 1400, 1600, 1800,
2000, 2200, 2400, 2600, 2800,
3000, 3200, 3400, 3600
```
题目 rating 会归入不超过它的最大桶。
例如：
```text
rating = 1450 → bucket:R1400
rating = 1890 → bucket:R1800
rating = 2400 → bucket:R2400
```
如果题目 rating 很低，最低也会归到：
```text
bucket:R800
```

## 4.2.2 时间衰减权重

每条记录会先得到一个基础权重。
源码中：
```text
AC_WEIGHT = 1.0
SUBMIT_ONLY_WEIGHT = 0.2
HALF_LIFE_DAYS = 60
```
当前主流程传入的是 AC 记录，所以通常基础权重是：
```text
base_weight = 1.0
```
如果记录有 `last_ac_time`，则使用：
```text
record_time = last_ac_time
```
时间衰减公式是：
```text
weight = base_weight * 0.5 ^ (delta_days / 60)
```
其中：
```text
delta_days = 当前日期 - last_ac_time
```
含义是：
```text
60 天前的记录，权重约为原来的一半
120 天前的记录，权重约为原来的四分之一
越近的行为权重越高
越早的行为权重越低
```
例如：
```text
今天刚 AC：weight ≈ 1.0
60 天前 AC：weight = 0.5
120 天前 AC：weight = 0.25
```
如果没有时间字段，则退化为：
```text
weight = base_weight
```
所以没有时间字段时，算法也能跑。

## 4.2.3 向量加权方式

对每条 AC 记录：
```text
取题目 tags
取题目 rating bucket
按时间衰减后的 weight 加到对应维度
```
例如一条记录：
```text
题目 tags = dfs and similar, trees
rating = 2400
weight = 0.7
```
那么向量里加：
```text
tag:dfs and similar += 0.7
tag:trees += 0.7
bucket:R2400 += 0.7
```
最后整个向量做 L2 归一化：
```text
vec = vec / ||vec||
```
所以输出的权重不是简单次数，而是：
```text
时间衰减加权 + 标签/难度累计 + 归一化
```

# 4.3 rating 粗筛相似用户

系统不会和所有用户直接算相似度，而是先按 rating 粗筛。
源码中：
```text
MAX_RATING_DIFF = 400
```
条件是：
```text
abs(other_user.rating - target_user.rating) <= 400
```
也就是说，只比较 rating 差距不超过 400 的用户。
这样做的目的：
```text
避免把能力层次差太远的用户作为相似用户
减少计算量
提高推荐题难度稳定性
```

# 4.4 计算用户相似度

对于每个候选用户，也取其 AC 记录，构建用户向量。
然后计算余弦相似度：
```text
sim(u, v) = u · v
```
因为两个向量都已经 L2 归一化，所以点积就是余弦相似度。
如果：
```text
sim > 0
```
则保留为相似用户。
最后按相似度从高到低排序，取前：
```text
TOP_K_NEIGHBORS = 10
```
也就是最多使用 10 个相似用户。

# 4.5 协同过滤候选题召回

系统从这些 top-K 相似用户中召回题目。
召回条件：
```text
相似用户 AC 过
当前用户没有接触过
```
接触过的定义是：
```text
SendList 中出现过
```
包括：
```text
AC 过
提交过
手动标记过
```
这些都会被排除，避免重复推荐。
每个候选题的协同过滤分数是：
```text
cf_score(problem) = 所有做过该题的相似用户相似度之和 / 所有邻居相似度之和
```
也就是用总相似度做归一化，保证 `s_cf` 落在 0 到 1 之间，与其他分数（rating、KG、time）量纲一致。

例如有三个相似用户做过同一道题：
```text
用户 A 相似度 0.8
用户 B 相似度 0.6
用户 C 相似度 0.4
邻居总相似度 = 0.8 + 0.6 + 0.4 = 1.8
```
那么：
```text
cf_score_raw = 0.8 + 0.6 + 0.4 = 1.8
cf_score = 1.8 / 1.8 = 1.0
```
归一化后，`s_cf` 取值范围为 [0, 1]，代表相似用户对该题的支持程度。如果只有部分邻居 AC 过该题，分数会相应降低。

# 4.6 协同过滤阶段的 KG 用户标签

系统在重排序前会构造：
```text
kg_user_tags = 用户选择标签 + 用户最近 AC 题的 tags
```
其中最近 tags 来自：
```text
get_recent_tags(target_records, limit=20)
```
也就是从最近的 AC 记录里提取最多 20 条记录对应的标签。
然后做知识图谱扩展：
```text
expanded_tags = get_expanded_tag_set(kg_user_tags)
```
这里就让协同过滤不仅看相似用户做过什么，也看候选题是否和当前用户最近训练方向有关。

# 4.7 时间复习分 `time_score`

协同过滤重排序中还有一个时间分：
```text
s_time = time_review_score(problem_tags, last_practice_map)
```
它不是用户向量里的时间衰减，而是候选题重排序时的复习/遗忘补偿。
系统先构建：
```text
last_practice_map[tag] = 用户最近一次练习该 tag 的时间
```
然后对候选题的每个 tag 计算：
```text
如果该 tag 没有练过：
    score 至少给 0.5

如果该 tag 练过：
    score = min(距离上次练习天数 / 120, 1.0)
```
最后对候选题所有 tags 取最大值：
```text
time_score = max(候选题各 tag 的时间分)
```
源码中：
```text
REVIEW_MAX_DAYS = 120
```
含义是：
```text
刚练过的标签：time_score 接近 0
很久没练的标签：time_score 逐渐升高
超过 120 天没练：time_score = 1
没练过的标签：time_score 至少 0.5
```
所以这个分数的两个作用：
```text
1. 给长期未练习的标签一点复习加分
2. 给用户未覆盖但相关的新标签一点探索加分
```

# 4.8 协同过滤最终重排序

每个候选题最终计算四个分数：
```text
s_cf
s_rating
s_kg
s_time
```

## 4.8.1 协同过滤分 `s_cf`

就是前面得到的：
```text
s_cf = 相似用户相似度加和
```
体现了：
```text
越多相似用户 AC 过
这些用户越相似
该题越值得推荐
```

## 4.8.2 rating 匹配分 `s_rating`

和冷启动一样：
```text
s_rating = max(0, 1 - |user_rating - problem_rating| / 800)
```
保证题目难度和用户 rating 接近。

## 4.8.3 知识图谱分 `s_kg`

先计算：
```text
s_kg = kg_match_score(problem_tags, kg_user_tags)
```
也就是看候选题标签是否命中：
```text
用户选择标签
用户最近训练标签
这些标签的 related / prerequisite 标签
```
此外，源码里还有：
```text
如果候选题 tags 与 expanded_tags 有交集：
    s_kg = max(s_kg, 0.5)
```
也就是说，只要候选题和知识图谱扩展标签有关系，KG 分至少给 0.5。
这会避免候选题虽然不是用户原始标签，但与用户训练路径相关时得分太低。

## 4.8.4 时间分 `s_time`

来自：
```text
time_review_score()
```
作用是鼓励复习很久没练的标签，或补充未覆盖标签。

## 4.8.5 最终协同过滤推荐分

源码中最终分数：
```text
final_score = 0.6 * s_cf
            + 0.2 * s_rating
            + 0.1 * s_kg
            + 0.1 * s_time
```
权重含义：
```text
s_cf：60%，主要依据相似用户行为
s_rating：20%，控制题目难度合适
s_kg：10%，保证知识结构相关
s_time：10%，加入遗忘/复习因素
```
排序方式：
```text
final_score 从高到低
```
取前 9 道题。
如果候选题不足 9 道，则 fallback 到：
```text
未接触过
rating 在 user_rating ± 500 范围内
按 Solved 从高到低
```
补足推荐结果。


# 5. 当前算法和原朴素算法的区别

原来的朴素算法是：
```text
冷启动：选什么标签就推什么标签
协同过滤：找 rating 接近用户，推荐他们做过的题
```
现在算法已经变成：
```text
冷启动：
用户标签 + rating 匹配 + 知识图谱扩展 + 综合排序

协同过滤：
rating 粗筛 + 用户向量 + 时间衰减 + 余弦相似度 KNN
+ 相似用户 AC 题召回 + KG / rating / time 重排序
```
区别是：
```text
1. 相似用户不再只靠 rating，而是靠用户做题画像向量
2. 用户画像不再只是做过题集合，而是 tag + rating bucket 权重向量
3. 用户画像里的题目权重加入了时间衰减
4. 知识图谱参与冷启动和重排序
5. 最终推荐结果不是简单召回，而是多因素加权排序
```


# 6. 当前源码和计划的一致性判断

按我之前的计划逐项对照：

|计划内容|当前源码是否实现|说明|
|---|--:|---|
|冷启动用用户选择标签|已实现|`get_user_selected_tags()`|
|冷启动用知识图谱扩展标签|已实现|`get_expanded_tag_set()`|
|冷启动考虑 rating 匹配|已实现|`rating_match_score()`|
|冷启动综合打分|已实现|`0.5 tag + 0.3 rating + 0.2 KG`|
|用户数量超过阈值后切协同过滤|已实现|`MIN_USERS_FOR_CF = 15`|
|当前用户做题数达到阈值后切协同过滤|已实现|`MIN_SOLVED_FOR_CF = 10`|
|用户向量化|已实现|`build_user_vector()`|
|tag 维度|已实现|`tag:<tag>`|
|rating bucket 维度|已实现|`bucket:Rxxxx`|
|时间衰减|已实现并已验证|依赖 `last_ac_time / last_submit_time`|
|rating 粗筛相似用户|已实现|`MAX_RATING_DIFF = 400`|
|余弦相似度 KNN|已实现|`cosine_similarity()` + top 10|
|相似用户 AC 题召回|已实现|邻居 `ac_count__gt=0`|
|KG 重排序|已实现|`s_kg`|
|时间复习分重排序|已实现|`s_time`|
|最终多因素分数|已实现|`0.6 CF + 0.2 rating + 0.1 KG + 0.1 time`|
|CF 分数归一化|已实现|除以邻居总相似度，s_cf ∈ [0,1]|


# 7. 用于答辩的算法描述

本系统采用两阶段混合推荐策略。冷启动阶段，系统根据用户选择的 Codeforces 标签构建初始兴趣集合，并通过轻量知识图谱扩展相关标签和先修标签。在候选题筛选后，系统综合标签匹配度、题目 rating 与用户 rating 的适配度以及知识图谱相关性进行排序，得到冷启动推荐结果。

当系统用户数量和当前用户历史 AC 题目数量达到阈值后，系统切换至基于用户向量的协同过滤推荐。系统将用户历史 AC 题目转换为由标签维度和 rating 难度分桶维度组成的稀疏向量，并根据最近 AC 时间进行指数衰减加权，使近期行为对用户画像影响更大。随后，系统先依据 rating 差距筛选候选用户，再通过余弦相似度计算用户间相似性，选取 top-K 相似用户召回候选题。最终，系统结合协同过滤支持度、难度匹配度、知识图谱匹配度和时间复习分进行重排序，生成最终推荐题单。


# 8. 当前算法的公式汇总

## 冷启动分数
```text
Score_cold = 0.5 * S_tag + 0.3 * S_rating + 0.2 * S_KG
```
其中：
```text
S_tag = |T_user ∩ T_problem| / |T_problem|
```
```text
S_rating = max(0, 1 - |R_user - R_problem| / 800)
```
```text
S_KG = avg(tag_score)
original 命中 = 1.0
related 命中 = 0.6
prerequisite 命中 = 0.4
```

## 时间衰减权重

```text
w = base_weight * 0.5 ^ (delta_days / 60)
```
其中：
```text
AC 记录 base_weight = 1.0
提交未 AC 记录 base_weight = 0.2
半衰期 = 60 天
```
当前协同过滤主流程主要使用 AC 记录，因此实际主要是：
```text
w = 1.0 * 0.5 ^ (delta_days / 60)
```

## 用户相似度

```text
sim(u, v) = normalized_vector(u) · normalized_vector(v)
```
因为向量已经归一化，所以就是余弦相似度。

## 协同过滤候选题分数

```text
S_CF(p) = sum(sim(u, v)) / total_sim
```
其中 `v` 是 AC 过题目 `p` 的 top-K 相似用户，`total_sim` 为所有 Top-K 邻居的相似度之和。归一化后 `S_CF` 取值范围为 [0, 1]。

## 时间复习分

```text
S_time = max over tags of min(days_since_last_practice(tag) / 120, 1)
```
如果该标签没有练过，则给：
```text
0.5
```

## 最终协同过滤重排序分数

```text
Score_final = 0.6 * S_CF
            + 0.2 * S_rating
            + 0.1 * S_KG
            + 0.1 * S_time
```

# 9. 原算法代码

新算法的逻辑都在
```
work\reco\code\problem\recommender
```
 中，
 原算法源码我也保留了。
旧算法主要在这两个文件里：
```
problem/problem_recommend.pyproblem/problem_recomm.py
```
其中：
```
problem_recommend.py
```
保留的是旧的偏冷启动 / item-based 推荐逻辑，里面还有 `recommend_by_item_id()`，会根据用户选择标签、历史标签、rating 范围和题目相似度做推荐。
```
problem_recomm.py
```
保留的是旧的 user-based 协同过滤逻辑，里面还有 `recommend_by_user_cf()`，它先找 rating 接近的用户，再根据共同做题计算相似度，然后推荐相似用户做过的题。