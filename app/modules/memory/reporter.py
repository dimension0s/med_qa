# app/modules/memory/reporter.py
"""
reporter - 维度三：阶段性医疗档案报告生成。

职责：
    当近期对话积累到一定数量时，提取这些对话的语义压缩和结构化信息，
    交由 LLM 生成一份包含时间线消解（以最新事实为准）的事实报告。
    生成后，将历史对话标记为已归档（is_archived = True）。
"""
import json
import uuid
from datetime import datetime, timezone
from sqlalchemy import update, select
from app.core.constants import LLM_PURPOSE_CHAT
from app.db.models import ChatMessage
from app.db.repositories.message_meta_repo import MessageMetaRepository
from app.db.repositories.message_repo import MessageRepository
from app.db.repositories.report_repo import ReportRepository
from app.db.session import get_session
from app.modules.llm.client import acomplete
from app.core.constants import LLM_PURPOSE_CHAT, LLM_PURPOSE_INTENT

# 触发归档的阈值：未归档的消息达到 10 条（即 5 轮对话）就强制压缩
ARCHIVE_THRESHOLD = 10


async def generate_report_if_needed(session_id: str) -> bool:
    """
    检查并生成医疗档案。如果生成了返回 True，否则返回 False。
    """
    with get_session() as db:
        # 1. 查询当前未归档的消息
        stmt = (
            select(ChatMessage)
            .where(ChatMessage.session_id == session_id)
            .where(ChatMessage.is_archived == False)
            .order_by(ChatMessage.created_time.asc())
        )
        unarchived_msgs = list(db.execute(stmt).scalars().all())

        # 未达到阈值，不触发
        if len(unarchived_msgs) < ARCHIVE_THRESHOLD:
            return False

        # 为了防止把刚聊完的最新几句总结进去导致上下文断层，保留最近的 2 条（1轮）不归档
        msgs_to_archive = unarchived_msgs[:-2]
        if len(msgs_to_archive) < 4:
            return False

        # 2. 准备提取 LLM 的上下文数据
        meta_repo = MessageMetaRepository(db)
        assistant_ids = [m.message_id for m in msgs_to_archive if m.role == "assistant"]
        metas = meta_repo.get_many(assistant_ids)

        history_blocks = []
        start_time = msgs_to_archive[0].created_time
        end_time = msgs_to_archive[-1].created_time

        for m in msgs_to_archive:
            time_str = m.created_time.strftime("%m-%d %H:%M")
            if m.role == "user":
                history_blocks.append(f"[{time_str}] 用户：{m.content}")
            elif m.role == "assistant":
                meta = metas.get(m.message_id)
                summary = meta.semantic_compression if meta else m.content[:100]
                history_blocks.append(f"[{time_str}] 助手摘要：{summary}")

        history_text = "\n".join(history_blocks)

        # 3. 调用 LLM 生成档案（带时间消解）
        prompt = f"""你是一位资深的医学档案管理员。以下是患者在过去一段时间内的对话时间线记录：
{history_text}

任务要求：
1. 冲突消解：如果时间线上存在状态冲突（例如：早期记录吃了A药，后期记录停用A药），必须以最新时间的记录为准，生成最终的事实状态。
2. 事实提炼：去除寒暄，提取出关键的疾病、症状、用药史、过敏史等客观事实。
3. 输出格式：请输出一个合法的 JSON 对象，不要包含多余解释。
格式示例：
{{
  "report_content": "一份不超过300字的精简医疗档案描述...",
  "facts_json": {{
    "diseases": ["高血压"],
    "symptoms": ["偶发头晕"],
    "current_medications": ["硝苯地平"],
    "allergies": []
  }}
}}"""

        raw_resp = await acomplete(LLM_PURPOSE_CHAT, prompt)

        # 解析 JSON
        try:
            cleaned = raw_resp.strip().removeprefix("```json").removesuffix("```").strip()
            data = json.loads(cleaned)
            report_content = data.get("report_content", "")
            facts_json = data.get("facts_json", {})
        except Exception:
            # 如果解析失败，使用纯文本兜底
            report_content = raw_resp.strip()
            facts_json = {}

        # 4. 写入 chat_reports 表，并归档旧消息
        report_repo = ReportRepository(db)
        report_repo.create(
            session_id=session_id,
            report_content=report_content,
            facts_json=facts_json,
            start_time=start_time,
            end_time=end_time,
        )

        # 5. 批量打上已归档标签
        archive_ids = [m.message_id for m in msgs_to_archive]
        db.execute(
            update(ChatMessage)
            .where(ChatMessage.message_id.in_(archive_ids))
            .values(is_archived=True)
        )
        db.commit()

        return True


async def search_facts_by_query(session_id: str, query: str) -> str:
    """
    从该用户的医疗档案中，简单匹配与当前查询相关的事实（占位：后期可换成向量检索）
    """
    with get_session() as db:
        repo = ReportRepository(db)
        reports = repo.list_by_session(session_id)

        # 简单粗暴：把所有报告的事实文本拼起来。如果报告很多，这里应该做向量检索
        facts_texts = []
        for r in reports:
            facts_texts.append(f"【档案日期: {r.end_time.strftime('%Y-%m-%d')}】\n{r.report_content}")

        return "\n\n".join(facts_texts)


async def is_fact_sufficient(query: str, facts_text: str) -> bool:
    """
    裁判：判断提取到的历史事实是否足以回答当前问题。
    如果足够，返回 True；如果还需要细节，返回 False。
    """
    if not facts_text or len(facts_text.strip()) < 10:
        return False

    prompt = f"""你是一名医疗档案评估员。请判断【历史事实】是否包含了足以回答【当前问题】的关键信息。

【历史事实】：
{facts_text}

【当前问题】：
{query}

任务要求：
1. 如果事实中直接包含了回答问题所需的药物名、疾病名或关键状态（如“已经停药”），请输出 "YES"。
2. 如果事实中提到了相关话题，但缺少具体细节（例如：只说了吃消炎药，但用户问的是吃了几天），需要进一步查阅具体对话，请输出 "NO"。
3. 完全无关，输出 "NO"。

请只输出 YES 或 NO，不要输出任何解释。"""

    try:
        response = await acomplete(LLM_PURPOSE_INTENT, prompt)
        return "YES" in response.upper()
    except Exception:
        return False  # 报错时兜底：认为不够，触发检索