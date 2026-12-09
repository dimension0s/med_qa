# app/modules/intent/prompt.py
"""
intent/prompt - 意图识别专用 prompt。

职责：
    构造发给 LLM 的意图分类指令。要求模型只输出一个意图名，便于解析。
"""

INTENT_SYSTEM_PROMPT = """你是一名医疗问答系统的意图分类器。请判断用户问题的意图类别，只输出一个英文单词，不要输出任何解释、标点或多余文字。

可选类别：
- emergency：紧急情况，需要立即急救（如胸痛伴冷汗、大出血、意识丧失、严重过敏）
- symptom：描述症状，询问可能原因或是否需要就医
- treatment：已有疾病诊断，询问治疗方案、指南、手术或康复
- medication：询问具体药物的用法、剂量、禁忌、副作用、相互作用（如"二甲双胍怎么吃""阿司匹林有什么副作用"）
- test：询问化验单、影像检查结果的解读
- knowledge：医学科普、概念解释、机制原理、术语含义（如"什么是半衰期""高血压是怎么形成的"）
- prevention：预防保健、生活方式、筛查建议
- referral：询问该挂什么科、就医流程、就诊准备
- chitchat：社交性问候、感谢、告别、寒暄（如"你好""谢谢""再见"），不涉及任何实质话题
- default：与医疗无关的实质性话题，或无法归入以上类别（如天气、新闻、编程问题）
- history_query：用户询问自己过往的病史、用药记录、检查结果或之前的对话内容（如"我之前吃了什么药"、"上次那个病怎么样了"）

只输出类别名，例如：symptom
"""


def build_intent_prompt(user_query: str) -> str:
    """构造意图识别 prompt。"""
    return f"{INTENT_SYSTEM_PROMPT}\n用户问题：{user_query}\n类别："