# app/modules/memory/store.py
"""
memory/store - 记忆模块统一入口。

职责：
    1. 写入：异步提取单轮对话的语义压缩和结构化信息，存入 message_meta。
    2. 读取：获取最近 N 轮的记忆（压缩文本 + JSON），拼装成供 LLM 使用的历史上下文。
"""
import asyncio
import json
import uuid
from typing import Any
import asyncio
from app.modules.memory.reporter import search_facts_by_query, is_fact_sufficient
from app.core.constants import LLM_PURPOSE_CHAT, LLM_PURPOSE_QUERY
from app.db.repositories.message_meta_repo import MessageMetaRepository
from app.db.repositories.message_repo import MessageRepository
from app.db.repositories.report_repo import ReportRepository
from app.db.session import get_session
from app.modules.llm.client import acomplete
from sqlalchemy import select, or_
from app.db.models import ChatMessage


# 读取历史的默认窗口大小（最近 5 轮 = 10 条消息）
_HISTORY_WINDOW = 5


class MemoryStore:
    """对话记忆的读写入口"""

    async def get_history_section(self, session_id: str, current_query: str = "") -> str:
        """
        1. 如果 current_query 明确是追问，先去查事实报告；
        2. 裁判判断事实是否足够；
        3. 足够则返回事实；不够则利用报告的时间范围，去查具体对话（精准关键词）；
        """
        # 【优化 1】如果当前查询极短或无意义，跳过事实检索，直接走近期逻辑
        if current_query and len(current_query.strip()) > 5:
            # 查报告
            with get_session() as db:
                report_repo = ReportRepository(db)
                latest_report = report_repo.get_latest_report(session_id)

            if latest_report:
                # 裁判判断（这里你之前写的 is_fact_sufficient 逻辑不变）
                is_sufficient = await is_fact_sufficient(current_query, latest_report.report_content)
                if is_sufficient:
                    return f"【历史医疗档案（足以回答当前问题）】：\n{latest_report.report_content}"
                else:
                    # 基于 facts_json 的精准跳板检索
                    # 1.从 facts_json 中提取实体
                    target_keywords = []
                    facts = latest_report.facts_json or {}

                    # 兼容两种可能的数据结构：直接是 list，或者包含在字典里
                    entities = facts if isinstance(facts, list) else facts.get("entities", [])
                    for ent in entities:
                        if isinstance(ent, dict):
                            # 拿到标准术语或原词
                            standard = ent.get("standard") or ent.get("original", "")
                            category = ent.get("category", "")
                            # 1.直接匹配（比如用户提到了药物名称）
                            # 如果这个实体在当前用户的提问中出现了（哪怕只是部分匹配）
                            if standard and standard in current_query:
                                target_keywords.append(standard)
                            # 2.如果实体没配上，检查是否命中了疾病或症状实体
                            elif category in ["diseases", "symptoms"] and standard:
                                # 做简单的同义词容错，比如“反酸”，“胃反酸”
                                if standard in current_query or current_query in standard:
                                    target_keywords.append(standard)
                    # 如果依然为空，兜底用整个query
                    if not target_keywords:
                        target_keywords = [current_query]

                    # 2.在时间区间内，用精准关键词去捞原始对话
                    with get_session() as db:
                        # 构造时间窗口查询
                        stmt = select(ChatMessage).where(
                            ChatMessage.session_id == session_id,
                            ChatMessage.created_time >= latest_report.start_time,
                            ChatMessage.created_time <= latest_report.end_time
                        )
                        # 动态拼装关键词的 OR 匹配（只要命中任意一个实体即可）
                        keyword_conditions = [ChatMessage.content.like(f"%{kw}%") for kw in target_keywords]
                        if keyword_conditions:
                            stmt = stmt.where(or_(*keyword_conditions))

                        stmt = stmt.limit(6)  # 最多捞 6 条作为细节补充
                        matched_msgs = list(db.execute(stmt).scalars().all())
                        # 3.组装最终返回
                        if matched_msgs:
                            context =  "\n".join([f"[{m.role}] {m.content}" for m in matched_msgs])
                            return (
                                f"【历史医疗档案摘要】：\n{latest_report.report_content}\n\n"
                                f"【档案相关的具体对话细节（依据实体 {target_keywords} 定位）】：\n{context}"
                            )
                        else:
                            # 如果关键词在时间区间内没命中，就把摘要返回
                            return f"【历史医疗档案（摘要）】：\n{latest_report.report_content}\n\n【系统提示】：未找到具体细节，建议基于摘要谨慎回答。"

        # 走原有逻辑：读近 N 轮且未归档的记录
        with get_session() as db:
            msg_repo = MessageRepository(db)
            meta_repo = MessageMetaRepository(db)

            # 只查询未归档的消息
            stmt = (
                select(ChatMessage)
                .where(ChatMessage.session_id == session_id)
                .where(ChatMessage.is_archived == False)
                .order_by(ChatMessage.created_time.desc())
                .limit(_HISTORY_WINDOW * 2)
            )
            msgs = list(db.execute(stmt).scalars().all())

            # 反转回正序
            messages = list(reversed(msgs))
            if not messages:
                return ""

            # 批量查询 assistant 消息对应的 meta 信息
            assistant_msg_ids = [m.message_id for m in messages if m.role == "assistant"]
            metas = meta_repo.get_many(assistant_msg_ids) if assistant_msg_ids else {}

            # 拼装上下文
            context_parts = []
            for m in messages:
                if m.role == "user":
                    context_parts.append(f"【用户提问】：{m.content}")
                elif m.role == "assistant":
                    meta = metas.get(m.message_id)

                    # 1. 提取语义压缩
                    if meta and meta.semantic_compression:
                        summary = meta.semantic_compression
                    else:
                        # 兜底：如果异步任务还没跑完，截取前 150 字
                        summary = m.content[:150] + "..." if len(m.content) > 150 else m.content
                    context_parts.append(f"【AI核心回答】：{summary}")

                    # 2. 提取结构化信息（如果有）
                    if meta and meta.structured_content:
                        struct_str = json.dumps(meta.structured_content, ensure_ascii=False)
                        context_parts.append(f"【关键医学信息】：{struct_str}")

            return "\n".join(context_parts)

    async def save_turn(
            self,
            session_id: str,
            question: str,
            answer: str,
            rewritten_query: str = "",
            intent: str = "",
            chunk_ids: list[str] | None = None,
    ) -> None:
        """
        写入一轮问答的原始信息。
        并且自动触发异步的后台任务，用于生成记忆压缩。
        """
        with get_session() as db:
            msg_repo = MessageRepository(db)
            meta_repo = MessageMetaRepository(db)

            # 1. 写入 chat_messages 表
            user_msg, asst_msg = msg_repo.create_turn(session_id, question, answer)

            # 2. 写入 message_meta 表（先记录当前轮的 rewritten_query 和 检索信息）
            meta_repo.upsert(
                asst_msg.message_id,
                rewritten_query=rewritten_query,
                meta={
                    "intent": intent,
                    "chunk_ids": chunk_ids or [],
                },
            )
            db.commit()

            # 拿到 message_id 供后台任务使用
            asst_msg_id = asst_msg.message_id

        # 3. 核心：创建后台异步任务，不阻塞主线程
        asyncio.create_task(
            self._extract_and_save_memory(
                message_id=asst_msg_id,
                question=question,
                answer=answer,
            )
        )

        # 4.触发维度三的检查任务
        from app.modules.memory.reporter import generate_report_if_needed
        asyncio.create_task(generate_report_if_needed(session_id))

    async def _extract_and_save_memory(self, message_id: uuid.UUID, question: str, answer: str):
        """
        内部异步任务：调用 LLM 提取结构化信息和语义压缩。
        """
        try:
            # 任务 1：语义压缩
            raw_text = f"答：{answer}"
            target_len = max(30, len(raw_text) // 6)
            compress_prompt = f"""
            你是一位医学专家,请将以下医学回答压缩至 {target_len} 字以内。
            要求：保留核心建议、药物名称及关键结论，剔除废话，使用专业术语。
            内容：{raw_text}
            """
            compressed_text = await acomplete(LLM_PURPOSE_CHAT, compress_prompt)
            compressed_text = compressed_text.strip()

            # 任务 2：结构化实体提取
            struct_prompt = f"""
            你是一位资深的临床医学分析师。
            请结合[对话原文]进行医学实体确认、属性标注和语义消歧。

            [对话原文]：用户问：{question} | AI答：{answer}

            任务要求：
            1.类别校正：修正类别（diseases/symptoms/drugs/body_parts/examinations/others）
            2.否定检测：识别是否被否定（如"未见异常"），状态标记为"否定"，否则"存在"
            3.状态识别：区分是"既往史"、"当前症状"还是"计划中"
            4.归一化：将口语（如"心口窝"）映射为标准术语（如"心前区"）
            5.如果实体有歧义，请基于上下文消歧

            输出格式：
            只输出合法的JSON对象数组格式，不要包含任何解释文字，不要用 ```json ``` 包裹。
            示例：
            [
              {{"original": "心口窝", "category": "body_parts", "standard": "心前区", "status": "存在"}},
              {{"original": "感冒", "category": "diseases", "standard": "上呼吸道感染", "status": "否定"}}
            ]
            """
            struct_raw = await acomplete(LLM_PURPOSE_CHAT, struct_prompt)

            # 清洗并解析 JSON
            try:
                # 去掉大模型可能自带的反引号
                struct_raw = struct_raw.strip().removeprefix("```json").removesuffix("```").strip()
                structured_json = json.loads(struct_raw)
                # 确保是列表类型，防止大模型输出单个字典
                if not isinstance(structured_json, list):
                    structured_json = [structured_json]
            except json.JSONDecodeError:
                structured_json = []  # 提取失败则静默降级

            # 任务 3：写入数据库
            with get_session() as db:
                meta_repo = MessageMetaRepository(db)
                meta_repo.upsert(
                    message_id=message_id,
                    semantic_compression=compressed_text,
                    structured_content=structured_json,
                )
                db.commit()

        except Exception as e:
            # 后台任务失败不应影响用户的正常聊天，这里可以做日志记录
            import logging
            logger = logging.getLogger(__name__)
            logger.error(f"记忆提取任务失败 (message_id={message_id}): {e}")


# 模块级单例，方便 rag_pipeline 直接导入
_memory_store = MemoryStore()


async def get_history_section(session_id: str, current_query: str = "") -> str:
    return await _memory_store.get_history_section(session_id, current_query)


async def save_turn(session_id: str, question: str, answer: str, rewritten_query: str = "", intent: str = "",
                    chunk_ids: list[str] | None = None) -> None:
    await _memory_store.save_turn(session_id, question, answer, rewritten_query, intent, chunk_ids)