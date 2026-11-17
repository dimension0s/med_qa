# 对用户问题做query改写：
# 第一轮：微调模型改写；第二轮：结合历史对话，补充历史信息
import os,json
import torch
import time
from typing import Optional,Tuple,List
from dataclasses import dataclass,field
from enum import Enum
from langchain_core.messages import HumanMessage
from history_manage import get_history_manager
from transformers import AutoModelForCausalLM,AutoTokenizer
from peft import PeftModel
from model_sft import SYSTEM_PROMPT

# 路径配置
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
MODEL_DIR = os.path.join(PROJECT_ROOT, "models", "Qwen2.5_1.5B_Instruct")
LORA_DIR = os.path.join(PROJECT_ROOT, "models", "query_rewrite_lora")

# 历史对话提示词
SECOND_ROUND_PROMPT = """
    你是一名专业的医疗助手。请结合历史对话和参考指南，将当前问题改写成完整的、适合医学检索的独立查询
            
    历史对话：{history_section}
    当前问题：{user_query}
            
    历史对话参考指南：
    1.分层参考：
    1）短期（第1-3轮对话）：对比长期，增加了原始答案片段(Original)，用于细节方面的理解和捕捉
    2）长期（第4-6轮对话）：提供了语义压缩(Compression)，用于理解对话脉络
    2.结构化识别：将query改写(QueryRef)及其结构化信息(Structured)结合起来分析，用于捕捉用户问题中的关键
    3.判断当前问题是否与历史对话相关联：如果相关，提取所需的历史信息（可能是疾病、症状、治疗方案、检查项目、诊断、药物等信息）并补充融合进当前问题中，
      如果不相关，不做改写，继续保持当前问题不变
    """

class RewriteStatus(Enum):
    """改写状态"""
    SUCCESS = 'success'
    FIRST_ROUND_FAILED = 'first_round_failed'
    SECOND_ROUND_FAILED = 'second_round_failed'
    ALL_FAILED = 'all_failed'


@dataclass
class RewriteResult:
    """改写结果"""
    original:str  # 原始问题
    first_round:Optional[str] = None  # 原始问题
    second_round:Optional[str] = None # 第一轮结果
    final:str = ""   # 最终结果
    status:RewriteStatus = RewriteStatus.SUCCESS  # 状态
    first_round_time_ms:float = 0.0  # 第一轮耗时
    second_round_time_ms: float = 0.0  # 第二轮耗时
    has_history:bool = False  # 是否有历史
    used_history:bool = False  # 是否实际使用了历史
    error_message:str = ""     # 错误信息


class FirstRoundRewriter:
    """第一轮改写：使用微调模型"""

    _instance = None
    _model = None
    _tokenizer = None
    _base_model = None

    def __new__(cls):
        """单例"""
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        """模型初始化"""
        if self._model is None:
            self._load_model()

    def _load_model(self):
        """加载微调后的模型"""
        print("[第一轮]正在加载微调模型...")
        self._tokenizer = AutoTokenizer.from_pretrained(
            MODEL_DIR,
            trust_remote_code=True
        )
        self._tokenizer.pad_token = self._tokenizer.eos_token
        self._tokenizer.padding_side = 'left'

        self._base_model = AutoModelForCausalLM.from_pretrained(
            MODEL_DIR,
            torch_dtype=torch.float16,
            device_map = 'auto',
            trust_remote_code=True
        )
        self._model = PeftModel.from_pretrained(self._base_model,LORA_DIR)
        self._model.eval()

        print("[第一轮]微调模型加载完成")

    @property
    def tokenizer(self):
        return self._tokenizer

    @property
    def model(self):
        return self._model

    def rewrite(self,user_query:str,max_new_tokens:int = 128)->Tuple[str,float]:
        """执行第一轮改写：
           Args:
            user_query: 用户原始问题
            max_new_tokens: 最大生成token数

           Returns:
            (改写结果, 耗时毫秒)
        """
        start = time.time()

        if not user_query or len(user_query.strip()) == 0:
            return user_query,0.0

        # 构建prompt
        prompt = (
            f"<|im_start|>system\n{SYSTEM_PROMPT}<|im_end|>\n"
            f"<|im_start|>user\n{user_query}<|im_end|>\n"
            f"<|im_start|>assistant\n"
        )

        inputs = self.tokenizer(prompt,return_tensors="pt").to(self.model.device)

        with torch.no_grad():
            outputs = self.model.generate(
                **inputs,
                max_new_tokens=max_new_tokens,
                do_sample=False,
                eos_token_id = self.tokenizer.eos_token_id,
                pad_token_id = self.tokenizer.pad_token_id
            )

        # 提取生成部分
        input_len = inputs["input_isd"].shape[1]
        generated_tokens = outputs[0][input_len:]
        prediction = self.tokenizer.decode(generated_tokens,skip_special_tokens=True).strip()

        # 改写结果为空或过短时返回原查询
        if len(prediction) < 3:
            prediction = user_query

        elapsed_ms = (time.time()-start)*1000

        return prediction,elapsed_ms


# 第二轮改写器（LLM+历史对话）
class SecondRoundRewriter:
    """第二轮改写：LLM+历史对话"""
    def __init__(self,llm,max_history_length:int = 1500):
        """初始化"""
        self.llm = llm
        self.history_manager = get_history_manager(long_term_limit=6)
        self.max_history_length = max_history_length

    def _truncate_history(self,history_section:str)->str:
        """截断过长的历史对话"""
        if len(history_section)>self.max_history_length:
            return history_section[:self.max_history_length]+"...(已截断)"
        return history_section

    def rewrite(self, current_query: str, history_section: str = "") -> Tuple[str, float, bool]:
        """
        第二轮改写
        :param current_query:当前问题（通常是第一轮改写后的结果）
        :param history_section:历史对话内容
        :return:(改写结果, 耗时毫秒, 是否使用了历史)
        """
        start = time.time()

        # 无历史或历史太短
        if not history_section or len(history_section.strip()) < 10:
            return current_query, 0.0, False

        # 截断历史
        truncated_history = self._truncate_history(history_section)

        # 构建prompt
        prompt = SECOND_ROUND_PROMPT.format(
            history_section=truncated_history,
            current_query=current_query
        )

        try:
            response = self.llm.invoke([HumanMessage(content=prompt)])
            rewritten = response.content.strip()

            # 清理格式：去掉可能出现的引号或前缀
            rewritten = rewritten.replace("改写结果：", "").strip()
            rewritten = rewritten.strip('"').strip("'")

            # 结果为空时返回原查询
            if not rewritten:
                rewritten = current_query

            elapsed_ms = (time.time() - start) * 1000

            # 判断是否实际使用了历史（结果与原查询不同）
            used_history = (rewritten != current_query)

            return rewritten, elapsed_ms, used_history
        except Exception as e:
            print(f"[第二轮]LLM调用失败:{e}")
            return current_query, 0.0, False



class QueryRewriter:
    """整合两轮改写"""
    def __init__(self,llm,
                 enable_first_round:bool=True,  # 是否启用第一轮（微调模型）
                 enable_second_round: bool = True,  # 是否启用第二轮（LLM+历史）
                 fallback_to_original: bool = True):  # 失败时是否降级到原始查询
        """初始化改写器"""
        self.enable_first_round = enable_first_round
        self.enable_second_round = enable_second_round
        self.fallback_to_original = fallback_to_original

        # 初始化第一轮改写（单例）
        if enable_first_round:
            self.first_round = FirstRoundRewriter()

        # 初始化第二轮改写器
        if enable_second_round:
            self.second_round = SecondRoundRewriter(llm)

    def rewrite(self,
                user_query: str,
                history_section: Optional[str] = None) -> RewriteResult:
        """执行两轮改写"""
        result = RewriteResult(original=user_query)
        result.has_history = bool(history_section and len(history_section.strip()) >= 10)

        current_query = user_query

        # 第一轮微调模型改写
        if self.enable_first_round:
            try:
                rewritten, elapsed_ms = self.first_round.rewrite(current_query)
                result.first_round = rewritten
                result.first_round_time_ms = elapsed_ms
                current_query = rewritten
                print(f"[第一轮] {elapsed_ms:.1f}ms: {user_query[:40]}... -> {rewritten[:40]}...")
            except Exception as e:
                error_msg = f"第一轮改写失败: {e}"
                print(f"[错误] {error_msg}")
                result.status = RewriteStatus.FIRST_ROUND_FAILED
                result.error_message = error_msg
                if not self.fallback_to_original:
                    return result

        # 第二轮llm结合历史
        if self.enable_second_round and result.has_history:
            try:
                rewritten, elapsed_ms, used_history = self.second_round.rewrite(
                    current_query, history_section
                )
                result.second_round = rewritten
                result.second_round_time_ms = elapsed_ms
                result.used_history = used_history

                if used_history:
                    current_query = rewritten
                    print(f"[第二轮] {elapsed_ms:.1f}ms: 结合历史完成 -> {rewritten[:40]}...")
                else:
                    print(f"[第二轮] {elapsed_ms:.1f}ms: 话题不相关，保持原样")
            except Exception as e:
                error_msg = f"第二轮改写失败: {e}"
                print(f"[错误] {error_msg}")
                result.status = RewriteStatus.SECOND_ROUND_FAILED
                result.error_message = error_msg
                if not self.fallback_to_original:
                    return result
        # 最终结果
        result.final = current_query

        # 如果两轮都失败且不降级，标记为全失败
        if (result.status in [RewriteStatus.FIRST_ROUND_FAILED, RewriteStatus.SECOND_ROUND_FAILED]
                and not self.fallback_to_original):
            result.status = RewriteStatus.ALL_FAILED

        return result

    def quick_rewrite(self,
                      user_query: str,
                      history_section: Optional[str] = None) -> str:
        """
        快捷方法：只返回最终的改写结果
        Args:
            user_query: 用户原始问题
            history_section: 历史对话内容（可选）
        Returns:
            改写后的查询字符串
        """
        result = self.rewrite(user_query, history_section)
        return result.final

    def batch_rewrite(self,
                      queries: List[str],
                      history_sections: Optional[List[str]] = None) -> List[RewriteResult]:
        """
        批量改写
        Args:
            queries: 用户问题列表
            history_sections: 对应的历史对话列表（可选）
        Returns:
            改写结果列表
        """
        results = []
        for i, query in enumerate(queries):
            history = history_sections[i] if history_sections else None
            result = self.rewrite(query, history)
            results.append(result)
        return results

# 便捷函数
def create_rewriter(llm, **kwargs) -> QueryRewriter:
    """创建Query改写器实例"""
    return QueryRewriter(llm, **kwargs)

# 测试
if __name__ == "__main__":
    # 注意：测试需要5090，租卡后先debug本脚本
    from llm import llm_query

    # 创建改写器
    rewriter = QueryRewriter(llm_query)

    print("-" * 30)
    print("Query 改写器测试")
    print("-" * 30)

    # 测试1：无历史
    print("\n[测试1] 无历史对话")
    result1 = rewriter.rewrite("29岁，痔疮漏疮，病史4-5年，用药效果不好")
    print(f"原始: {result1.original}")
    print(f"第一轮: {result1.first_round}")
    print(f"最终: {result1.final}")
    print(f"耗时: {result1.first_round_time_ms:.1f}ms")

    # 测试2：有相关历史
    print("\n[测试2] 有相关历史对话")
    history2 = """用户：我最近咳嗽很厉害，还发烧38.5度
    助手：请问咳嗽有痰吗？持续几天了？
    用户：有黄痰，已经3天了"""
    result2 = rewriter.rewrite("需要吃什么药？", history_section=history2)
    print(f"原始: {result2.original}")
    print(f"第一轮: {result2.first_round}")
    print(f"第二轮: {result2.second_round}")
    print(f"最终: {result2.final}")
    print(f"耗时: 第一轮 {result2.first_round_time_ms:.1f}ms, 第二轮 {result2.second_round_time_ms:.1f}ms")

    # 测试3：不相关历史
    print("\n[测试3] 不相关历史对话")
    history3 = """用户：我脚扭伤了，很痛
    助手：建议冰敷，减少活动"""
    result3 = rewriter.rewrite("高血压需要注意什么？", history_section=history3)
    print(f"原始:{result3.original}")
    print(f"第一轮:{result3.first_round}")
    print(f"第二轮:{result3.second_round}")  # 应该等于第一轮结果
    print(f"最终:{result3.final}")
    print(f"使用了历史:{result3.used_history}")

    # 测试4：快捷方法
    print("\n[测试4] 快捷方法")
    final = rewriter.quick_rewrite("严重吗？", history_section=history2)
    print(f"快捷结果:{final}")

    print("\n" + "-" * 30)
    print("测试完成")
    print("-" * 30)
