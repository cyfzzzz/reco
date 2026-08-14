import json
import re
import requests
from .config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL


def markdown_to_html(text):
    """Convert Markdown text to HTML (pure Python, no dependencies)."""
    if not text:
        return ""

    lines = text.split("\n")
    out = []
    in_code_block = False
    in_mermaid = False
    mermaid_lines = []
    in_list = False
    list_type = None

    def escape(s):
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    def process_inline(s):
        s = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', s)
        s = re.sub(r'\*(.+?)\*', r'<em>\1</em>', s)
        s = re.sub(r'`([^`]+)`', r'<code>\1</code>', s)
        s = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'<a href="\2" target="_blank">\1</a>', s)
        return s

    def is_table_row(line):
        return bool(re.match(r'^\|.+\|$', line.strip()))

    def parse_table_row(line):
        cells = [c.strip() for c in line.strip().split("|")[1:-1]]
        return cells

    def is_separator_row(line):
        return bool(re.match(r'^\|[\s\-:|]+\|$', line.strip()))

    def render_table(rows):
        if len(rows) < 1:
            return ""
        header_cells = parse_table_row(rows[0])
        data_start = 1
        if len(rows) > 1 and is_separator_row(rows[1]):
            data_start = 2
        body_rows = rows[data_start:]

        html = '<table style="border-collapse:collapse;width:100%;margin:10px 0;">'
        html += "<thead><tr>"
        for cell in header_cells:
            html += f'<th style="border:1px solid #ddd;padding:8px 12px;background:#f5f5f5;text-align:left;">{process_inline(escape(cell))}</th>'
        html += "</tr></thead><tbody>"
        for row in body_rows:
            html += "<tr>"
            for cell in parse_table_row(row):
                html += f'<td style="border:1px solid #ddd;padding:8px 12px;">{process_inline(escape(cell))}</td>'
            html += "</tr>"
        html += "</tbody></table>"
        return html

    i = 0
    while i < len(lines):
        line = lines[i]

        if line.strip().startswith("```"):
            if in_code_block:
                out.append("</code></pre>")
                in_code_block = False
            elif in_mermaid:
                out.append('<div class="mermaid">')
                out.append("\n".join(mermaid_lines))
                out.append("</div>")
                in_mermaid = False
                mermaid_lines = []
            else:
                if in_list:
                    out.append(f"</{list_type}>")
                    in_list = False
                    list_type = None
                lang = line.strip()[3:].strip()
                if lang.lower() == "mermaid":
                    in_mermaid = True
                    mermaid_lines = []
                else:
                    out.append(f'<pre><code class="language-{lang}">' if lang else "<pre><code>")
                    in_code_block = True
            i += 1
            continue

        if in_code_block:
            out.append(escape(line))
            i += 1
            continue

        if in_mermaid:
            mermaid_lines.append(line)
            i += 1
            continue

        stripped = line.strip()

        if not stripped:
            if in_list:
                out.append(f"</{list_type}>")
                in_list = False
                list_type = None
            i += 1
            continue

        # Table: collect consecutive table rows
        if is_table_row(stripped):
            if in_list:
                out.append(f"</{list_type}>")
                in_list = False
                list_type = None
            table_rows = []
            while i < len(lines) and is_table_row(lines[i].strip()):
                table_rows.append(lines[i].strip())
                i += 1
            out.append(render_table(table_rows))
            continue

        if re.match(r'^#{1,6} (.+)$', stripped):
            if in_list:
                out.append(f"</{list_type}>")
                in_list = False
                list_type = None
            m = re.match(r'^(#{1,6}) (.+)$', stripped)
            level = len(m.group(1))
            content = process_inline(escape(m.group(2)))
            out.append(f"<h{level}>{content}</h{level}>")
            i += 1
            continue

        if re.match(r'^[-*_]{3,}$', stripped):
            if in_list:
                out.append(f"</{list_type}>")
                in_list = False
                list_type = None
            out.append("<hr>")
            i += 1
            continue

        if stripped.startswith("> "):
            if in_list:
                out.append(f"</{list_type}>")
                in_list = False
                list_type = None
            content = process_inline(escape(stripped[2:]))
            out.append(f"<blockquote>{content}</blockquote>")
            i += 1
            continue

        ul_match = re.match(r'^- (.+)$', stripped)
        ol_match = re.match(r'^\d+\. (.+)$', stripped)

        if ul_match or ol_match:
            current_type = "ul" if ul_match else "ol"
            content = ul_match.group(1) if ul_match else ol_match.group(1)

            if not in_list or list_type != current_type:
                if in_list:
                    out.append(f"</{list_type}>")
                out.append(f"<{current_type}>")
                in_list = True
                list_type = current_type

            out.append(f"<li>{process_inline(escape(content))}</li>")
            i += 1
            continue

        if in_list:
            out.append(f"</{list_type}>")
            in_list = False
            list_type = None

        out.append(f"<p>{process_inline(escape(stripped))}</p>")
        i += 1

    if in_list:
        out.append(f"</{list_type}>")
    if in_mermaid:
        out.append('<div class="mermaid">')
        out.append("\n".join(mermaid_lines))
        out.append("</div>")
    if in_code_block:
        out.append("</code></pre>")

    return "".join(out)


def _call_llm(system_prompt, user_prompt, temperature=0.7, max_tokens=2048):
    """Call the LLM API (DeepSeek by default, OpenAI-compatible)."""
    if not LLM_API_KEY:
        return None, "LLM API Key 未配置，请在 recommender/config.py 中设置 LLM_API_KEY"

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {LLM_API_KEY}"
    }
    payload = {
        "model": LLM_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ],
        "temperature": temperature,
        "max_tokens": max_tokens
    }

    try:
        resp = requests.post(
            f"{LLM_BASE_URL}/v1/chat/completions",
            headers=headers,
            json=payload,
            timeout=60
        )
        if resp.status_code != 200:
            return None, f"LLM API 返回错误: {resp.status_code} {resp.text[:300]}"
        data = resp.json()
        content = data["choices"][0]["message"]["content"]
        return content, None
    except requests.exceptions.Timeout:
        return None, "LLM API 请求超时，请稍后重试"
    except requests.exceptions.ConnectionError:
        return None, "无法连接到 LLM API，请检查网络或 API 地址配置"
    except Exception as e:
        return None, f"LLM API 调用异常: {str(e)}"


def generate_recommendation_explanation(user_id, user_rating, algorithm, recommendations):
    """Generate human-readable explanation for why each problem was recommended."""
    if not recommendations:
        return None, "当前无推荐数据"

    rec_summary = []
    for i, prob in enumerate(recommendations[:9], 1):
        rec_summary.append(
            f"{i}. [{prob['ID']}] {prob['Title']} | "
            f"Tags: {prob['Tags']} | Rating: {prob['Rating']} | Solved: {prob['Solved']}"
        )
    rec_text = "\n".join(rec_summary)

    system_prompt = (
        "你是一名 Codeforces 算法竞赛的资深教练，擅长用通俗易懂的语言向学生解释题目推荐的理由。"
        "你的解释要简洁（每个题目2-3句话）、有针对性、能激发学生的练习动力。"
        "用中文回复，语气亲切专业。"
    )

    user_prompt = f"""用户信息：
- 用户ID：{user_id}
- 当前 Rating：{user_rating}
- 推荐算法：{algorithm}

当前推荐的题目列表：
{rec_text}

请针对以上每道题目，写一段简短的"推荐理由"，解释：
1. 这道题为什么适合该用户（结合难度、知识点、用户画像）
2. 练习这道题能带来什么提升

请按以下格式输出（每道题一行标题+一段理由）：
### 题目推荐理由
**1. [题目ID] 题目名称**
推荐理由：...
（以此类推）"""

    return _call_llm(system_prompt, user_prompt, temperature=0.7, max_tokens=2048)


def generate_per_problem_reasons(user_id, user_rating, algorithm, recommendations):
    """Generate per-problem recommendation reasons in structured JSON format.

    Returns a list of {ID, title, reason} dicts suitable for Hydro frontend consumption.
    """
    if not recommendations:
        return None, "当前无推荐数据"

    rec_summary = []
    for i, prob in enumerate(recommendations[:9], 1):
        rec_summary.append(
            f"{i}. [{prob['ID']}] {prob['Title']} | "
            f"Tags: {prob['Tags']} | Rating: {prob['Rating']} | Solved: {prob['Solved']}"
        )
    rec_text = "\n".join(rec_summary)

    system_prompt = (
        "你是一名 Codeforces 算法竞赛的资深教练。"
        "你必须只输出合法的 JSON 数组，不要输出任何其他文字、注释或 Markdown。"
    )

    user_prompt = f"""用户信息：
- 用户ID：{user_id}
- 当前 Rating：{user_rating}
- 推荐算法：{algorithm}

当前推荐的题目列表：
{rec_text}

请为每道题目生成一句简短的推荐理由（中文，20-40字），解释为什么推荐这道题给该用户。

严格按以下 JSON 格式输出（只输出 JSON，不要其他内容）：
[
  {{"ID": "题目ID", "reason": "推荐理由"}},
  ...
]"""

    content, error = _call_llm(system_prompt, user_prompt, temperature=0.7, max_tokens=2048)
    if error:
        return None, error

    reasons = _parse_per_problem_json(content, recommendations)
    if reasons is None:
        return None, f"LLM 返回的 JSON 解析失败，原始响应: {content[:500]}"
    return reasons, None


def _parse_per_problem_json(llm_response, recommendations):
    """Parse the LLM JSON response into a list of {ID, title, reason} dicts."""
    text = llm_response.strip()
    # Strip ```json / ``` wrappers
    if text.startswith("```"):
        text = re.sub(r'^```(?:json)?\s*\n?', '', text)
        text = re.sub(r'\n?```\s*$', '', text)

    # Extract the first JSON array
    start = text.find("[")
    end = text.rfind("]")
    if start == -1 or end == -1 or start >= end:
        return None
    json_str = text[start:end + 1]

    try:
        parsed = json.loads(json_str)
    except json.JSONDecodeError:
        return None

    if not isinstance(parsed, list):
        return None

    rec_map = {p["ID"]: p["Title"] for p in recommendations}
    result = []
    for item in parsed:
        if not isinstance(item, dict):
            continue
        pid = str(item.get("ID", "")).strip()
        reason = str(item.get("reason", "")).strip()
        if not pid or not reason:
            continue
        result.append({
            "ID": pid,
            "title": rec_map.get(pid, ""),
            "reason": reason
        })
    return result if result else None


def generate_learning_path(user_id, user_rating, target_records_summary, selected_tags):
    """Generate a personalized learning path plan."""
    system_prompt = (
        "你是一名 Codeforces 算法竞赛的资深教练，擅长为不同水平的学生制定个性化的学习路径规划。"
        "你的学习计划要具体、可执行、有阶段性目标。用中文回复，语气鼓励且专业。"
    )

    user_prompt = f"""用户信息：
- 用户ID：{user_id}
- 当前 Rating：{user_rating}
- 近期练习标签：{selected_tags if selected_tags else '未选择特定方向'}
- 历史做题概况：{target_records_summary}

请为该用户制定一个 4-6 周的算法学习路径规划，包含：
1. **当前水平评估**（1-2句话）
2. **阶段性目标**（分3个阶段，每阶段1-2周）
3. **每阶段的学习重点**（具体标签/知识点 + 建议题目 Rating 范围）
4. **关键建议**（学习方法、比赛策略等，2-3条）

输出使用 Markdown 格式，结构清晰。"""

    return _call_llm(system_prompt, user_prompt, temperature=0.8, max_tokens=2048)


def get_ai_assistant_data(user_id, user_rating, algorithm, recommendations, target_records, selected_tags):
    """Main entry point: generate both explanation and learning path."""
    rec_summary = []
    if target_records:
        recent = target_records[:10]
        tags_set = set()
        for r in recent:
            prob = getattr(r, "problem", None)
            if prob:
                for t in (prob.Tags or "").split(","):
                    t = t.strip()
                    if t:
                        tags_set.add(t)
        rec_summary.append(f"最近练习题目数: {len(target_records)}")
        rec_summary.append(f"涉及标签: {', '.join(sorted(tags_set)[:15])}")
    else:
        rec_summary.append("暂无历史做题记录")

    explanation, err1 = generate_recommendation_explanation(
        user_id, user_rating, algorithm, recommendations
    )
    learning_path, err2 = generate_learning_path(
        user_id, user_rating, "\n".join(rec_summary), selected_tags
    )
    per_problem_reasons, err3 = generate_per_problem_reasons(
        user_id, user_rating, algorithm, recommendations
    )

    return {
        "explanation": markdown_to_html(explanation) if explanation else None,
        "explanation_error": err1,
        "learning_path": markdown_to_html(learning_path) if learning_path else None,
        "learning_path_error": err2,
        "per_problem_reasons": per_problem_reasons,
        "per_problem_reasons_error": err3,
    }
