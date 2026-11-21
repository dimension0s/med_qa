# app/modules/query/rewriter.py
"""
query/rewriter - Query 改写模块。

职责：
    第一轮：用 LoRA 微调模型改写用户 query，使其更适合医学检索。
    第二轮：结合历史对话整合（当前留参数，依赖 memory 模块，暂不实现）。

同步与异步：
    - rewrite() / FirstRoundRewriter.rewrite() 为同步版本，供脚本和同步调用方使用；
    - arewrite() / FirstRoundRewriter.arewrite() 为异步版本，供 FastAPI 等异步调用方使用。
      第一轮的 model.generate 是同步 CPU/GPU 计算，用 asyncio.to_thread 放到线程池，
      避免阻塞事件循环。

设计：
    - FirstRoundRewriter 单例，懒加载基座 + LoRA adapter，避免重复加载；
    - RewriteResult 含原始、第一轮、最终结果和耗时；
    - history_section 参数预留，当前为空时跳过第二轮。
"""
import asyncio
import time
from dataclasses import dataclass
from enum import Enum
from typing import Optional

from app.core.config import settings
from app.modules.query.second_round import second_round_rewrite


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

        # GPU 用 float16，CPU 用 float32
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
        """
        同步改写。返回 (改写结果, 耗时毫秒)。
        首次调用会加载模型，耗时较长；后续调用复用已加载的模型。
        """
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
        """
        异步改写。把同步 generate 放到线程池，避免阻塞事件循环。
        返回 (改写结果, 耗时毫秒)。
        """
        return await asyncio.to_thread(self.rewrite, user_query, max_new_tokens)


class QueryRewriter:
    """
    整合两轮改写。
    当前只实现第一轮；第二轮依赖 memory 和 LLM，留参数占位。
    """

    def __init__(self, enable_first_round: bool = True, enable_second_round: bool = False):
        self.enable_first_round = enable_first_round
        self.enable_second_round = enable_second_round
        self._first = FirstRoundRewriter() if enable_first_round else None


    # ------------------------------------------------------------
    # 同步版本
    # ------------------------------------------------------------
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

        # 第二轮占位：等 memory + LLM 接好后实现
        # if self.enable_second_round and result.has_history:
        #     ...

        result.final = current
        return result

    def quick_rewrite(self, user_query: str, history_section: str | None = None) -> str:
        return self.rewrite(user_query, history_section).final

    # ------------------------------------------------------------
    # 异步版本
    # ------------------------------------------------------------
    async def arewrite(self, user_query: str, history_section: str | None = None) -> RewriteResult:
        result = RewriteResult(original=user_query)
        result.has_history = bool(history_section and len(history_section.strip()) >= 10)
        current = user_query

        # 第一轮
        if self.enable_first_round and self._first:
            try:
                rewritten, ms = await self._first.arewrite(current)
                result.first_round = rewritten
                result.first_round_time_ms = ms
                current = rewritten
            except Exception as e:
                result.status = RewriteStatus.FIRST_ROUND_FAILED
                result.error_message = f"第一轮改写失败: {e}"

        # 第二轮：有历史才跑
        if self.enable_second_round and result.has_history and history_section:
            try:
                rewritten, ms, used = await second_round_rewrite(current, history_section)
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

    async def aquick_rewrite(self, user_query: str, history_section: str | None = None) -> str:
        return (await self.arewrite(user_query, history_section)).final