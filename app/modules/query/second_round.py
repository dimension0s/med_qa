# app/modules/query/second_round.py
"""
query/second_round - 第二轮改写：LLM + 历史对话。

职责：
    结合历史对话，判断当前问题是否依赖历史，依赖则改写为完整的医学检索查询，
    不依赖则原样返回。判断和改写合并成一次 LLM 调用，省延迟。
    失败或超时时降级到第一轮改写结果，不阻塞主链路。
"""
import time

from app.core.constants import LLM_PURPOSE_QUERY
from app.modules.llm.client import acomplete

# 历史总长度上限，超出时截断，避免 prompt 过长影响改写质量
_MAX_HISTORY_LENGTH = 2000

SECOND_ROUND_PROMPT = """你是一名专业的医疗助手。请结合历史对话和参考指南，将当前问题改写成完整的、适合医学检索的独立查询。

历史对话：{history_section}
当前问题：{user_query}

历史对话参考指南：
1.分层参考：
1）短期（第1-3轮对话）：对比长期，增加了原始答案片段(Original)，用于细节方面的理解和捕捉
2）长期（第4-6轮对话）：提供了语义压缩(Compression)，用于理解对话脉络
2.结构化识别：将query改写(QueryRef)及其结构化信息(Structured)结合起来分析，用于捕捉用户问题中的关键
3.判断当前问题是否与历史对话相关联：如果相关，提取所需的历史信息（可能是疾病、症状、治疗方案、检查项目、诊断、药物等信息）并补充融合进当前问题中，
  如果不相关，不做改写，继续保持当前问题不变
4.改写应简洁，只补充必要的上下文信息，不要扩展用户未询问的内容

只输出改写结果或原问题，不要解释。"""


def _truncate_history(history_section: str) -> str:
    """截断过长的历史，优先保留最近的部分（短期记忆在末尾）。"""
    if len(history_section) <= _MAX_HISTORY_LENGTH:
        return history_section
    # 保留末尾（最近的对话），前面加省略标记
    return "...(更早内容已省略)\n" + history_section[-_MAX_HISTORY_LENGTH:]


class SecondRoundRewriter:
    """第二轮改写：LLM + 历史对话。"""

    def __init__(self, max_history_length: int = _MAX_HISTORY_LENGTH):
        self.max_history_length = max_history_length

    async def arewrite(self, current_query: str, history_section: str) -> tuple[str, float, bool]:
        """
        异步第二轮改写。
        返回 (改写结果, 耗时毫秒, 是否实际使用了历史)。
        无历史或历史过短时直接返回原 query，不调 LLM。
        """
        start = time.time()

        # 无历史或历史太短，跳过
        if not history_section or len(history_section.strip()) < 10:
            return current_query, 0.0, False

        truncated = _truncate_history(history_section)
        prompt = SECOND_ROUND_PROMPT.format(
            history_section=truncated,
            user_query=current_query,
        )

        try:
            response = await acomplete(LLM_PURPOSE_QUERY, prompt)
            rewritten = response.strip()

            # 清理可能的格式前缀
            rewritten = rewritten.replace("改写结果：", "").strip()
            rewritten = rewritten.strip('"').strip("'")

            # 空结果降级到原 query
            if not rewritten or len(rewritten) < 2:
                rewritten = current_query

            elapsed_ms = (time.time() - start) * 1000
            used_history = rewritten != current_query
            return rewritten, elapsed_ms, used_history

        except Exception:
            # 失败降级到第一轮结果，不阻塞主链路
            return current_query, (time.time() - start) * 1000, False


# 单例，避免重复构造
_second_round = SecondRoundRewriter()


async def second_round_rewrite(
    current_query: str, history_section: str
) -> tuple[str, float, bool]:
    """模块级便捷函数，供 QueryRewriter 调用。"""
    return await _second_round.arewrite(current_query, history_section)