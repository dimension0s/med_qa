# app/modules/query/rewriter.py
"""
query/rewriter - Query 改写模块。

职责：
    第一轮：用 LoRA 微调模型改写用户 query，使其更适合医学检索。
    第二轮：结合历史对话记忆（摘要+JSON结构），将当前问题补全为独立查询。
"""
import asyncio
import time
from dataclasses import dataclass
from enum import Enum
from typing import Optional

from app.core.config import settings
from app.core.constants import LLM_PURPOSE_QUERY
from app.modules.llm.client import acomplete


class RewriteStatus(Enum):
    SUCCESS = "success"
    FIRST_ROUND_FAILED = "first_round_failed"
    SECOND_ROUND_FAILED = "second_round_failed"
    ALL_FAILED = "all_failed"


@dataclass
class RewriteResult:
    original: str
    first_round: Optional[str] = None
    second_round: Optional[str] = None
    final: str = ""
    status: RewriteStatus = RewriteStatus.SUCCESS
    first_round_time_ms: float = 0.0
    second_round_time_ms: float = 0.0
    has_history: bool = False
    used_history: bool = False
    error_message: str = ""


class FirstRoundRewriter:
    """第一轮：LoRA 微调模型改写。单例，懒加载。"""

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._loaded = False
        return cls._instance

    def _load(self):
        """懒加载基座 + LoRA adapter。同步，首次调用会阻塞几秒。"""
        if self._loaded:
            return
        import torch
        from peft import PeftModel
        from transformers import AutoModelForCausalLM, AutoTokenizer

        base_dir = settings.query_base_model_dir
        lora_dir = settings.query_lora_dir

        self._tokenizer = AutoTokenizer.from_pretrained(base_dir, trust_remote_code=True)
        self._tokenizer.pad_token = self._tokenizer.eos_token
        self._tokenizer.padding_side = "left"

        dtype = torch.float16 if torch.cuda.is_available() else torch.float32
        device_map = "auto" if torch.cuda.is_available() else None

        base = AutoModelForCausalLM.from_pretrained(
            base_dir,
            dtype=dtype,
            device_map=device_map,
            trust_remote_code=True,
        )
        self._model = PeftModel.from_pretrained(base, lora_dir)
        self._model.eval()
        self._loaded = True

    def rewrite(self, user_query: str, max_new_tokens: int = 128) -> tuple[str, float]:
        """同步改写。返回 (改写结果, 耗时毫秒)。"""
        import torch

        start = time.time()
        if not user_query or not user_query.strip():
            return user_query, 0.0

        self._load()

        system_prompt = settings.query_system_prompt
        prompt = (
            f"<|im_start|>system\n{system_prompt}<|im_end|>\n"
            f"<|im_start|>user\n{user_query}<|im_end|>\n"
            f"<|im_start|>assistant\n"
        )
        inputs = self._tokenizer(prompt, return_tensors="pt").to(self._model.device)

        with torch.no_grad():
            outputs = self._model.generate(
                **inputs,
                max_new_tokens=max_new_tokens,
                do_sample=False,
                eos_token_id=self._tokenizer.eos_token_id,
                pad_token_id=self._tokenizer.pad_token_id,
            )

        input_len = inputs["input_ids"].shape[1]
        generated = outputs[0][input_len:]
        prediction = self._tokenizer.decode(generated, skip_special_tokens=True).strip()

        if len(prediction) < 3:
            prediction = user_query

        return prediction, (time.time() - start) * 1000

    async def arewrite(self, user_query: str, max_new_tokens: int = 128) -> tuple[str, float]:
        """异步改写。把同步 generate 放到线程池，避免阻塞事件循环。"""
        return await asyncio.to_thread(self.rewrite, user_query, max_new_tokens)


# ============================================================
# 第二轮：结合历史记忆的 LLM 改写
# ============================================================
SECOND_ROUND_PROMPT = """你是一名专业的医疗助手。请结合下方的【历史对话记忆】，将用户的【当前问题】改写为完整的、适合医学检索的独立查询。

【历史对话记忆】
{history_section}

【当前问题】
{user_query}

【改写指南】
1. 实体补全：如果当前问题包含代词（如"这个药"、"那种病"、"还疼吗"），请务必从历史记忆中提取准确的疾病、药物、症状名称进行替换。
2. 背景融合：如果当前问题与历史强相关，请将必要的病史背景融入当前问题中，使其成为一个信息完整的独立提问。
3. 若当前问题与历史完全无关（开启了新话题），请直接返回当前问题，不要强行加戏。
4. 只输出改写后的最终查询结果，绝对不要输出任何解释或前缀。
"""


class SecondRoundRewriter:
    """第二轮：LLM + 历史记忆。"""

    def __init__(self, max_history_length: int = 2500):
        self.max_history_length = max_history_length

    def _truncate_history(self, history_section: str) -> str:
        """截断过长的历史，优先保留最近的部分。"""
        if len(history_section) <= self.max_history_length:
            return history_section
        return "...(更早的记忆已省略)\n" + history_section[-self.max_history_length:]

    async def arewrite(self, current_query: str, history_section: str) -> tuple[str, float, bool]:
        """
        异步第二轮改写。
        返回 (改写结果, 耗时毫秒, 是否实际使用了历史)。
        """
        start = time.time()

        if not history_section or len(history_section.strip()) < 10:
            return current_query, 0.0, False

        truncated = self._truncate_history(history_section)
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

        except Exception as e:
            # 失败降级到第一轮结果，不阻塞主链路
            return current_query, (time.time() - start) * 1000, False


# ============================================================
# 统一入口
# ============================================================
class QueryRewriter:
    """
    整合两轮改写。
    """

    def __init__(self, enable_first_round: bool = True, enable_second_round: bool = True):
        self.enable_first_round = enable_first_round
        self.enable_second_round = enable_second_round
        self._first = FirstRoundRewriter() if enable_first_round else None
        self._second = SecondRoundRewriter() if enable_second_round else None

    async def arewrite(self, user_query: str, history_section: str | None = None) -> RewriteResult:
        result = RewriteResult(original=user_query)
        result.has_history = bool(history_section and len(history_section.strip()) >= 10)
        current = user_query

        # 第一轮：LoRA 领域改写（降噪）
        if self.enable_first_round and self._first:
            try:
                rewritten, ms = await self._first.arewrite(current)
                result.first_round = rewritten
                result.first_round_time_ms = ms
                current = rewritten
            except Exception as e:
                result.status = RewriteStatus.FIRST_ROUND_FAILED
                result.error_message = f"第一轮改写失败: {e}"

        # 第二轮：结合历史上下文改写（补全实体）
        if self.enable_second_round and self._second and result.has_history and history_section:
            try:
                rewritten, ms, used = await self._second.arewrite(current, history_section)
                result.second_round = rewritten
                result.second_round_time_ms = ms
                result.used_history = used
                if used:
                    current = rewritten
            except Exception as e:
                result.status = RewriteStatus.SECOND_ROUND_FAILED
                result.error_message = f"第二轮改写失败: {e}"

        result.final = current
        return result

    # 保留同步版本给脚本调试用
    def rewrite(self, user_query: str, history_section: str | None = None) -> RewriteResult:
        result = RewriteResult(original=user_query)
        result.has_history = bool(history_section and len(history_section.strip()) >= 10)
        current = user_query

        if self.enable_first_round and self._first:
            try:
                rewritten, ms = self._first.rewrite(current)
                result.first_round = rewritten
                result.first_round_time_ms = ms
                current = rewritten
            except Exception as e:
                result.status = RewriteStatus.FIRST_ROUND_FAILED
                result.error_message = f"第一轮改写失败: {e}"

        # 同步版本无法直接调用异步的 acomplete，如果有需要，可在此处使用 asyncio.run()
        result.final = current
        return result