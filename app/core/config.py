# app/core/config.py
"""
config - 全局配置。

职责：
    用 pydantic-settings 从 .env 读取配置，集中管理数据库、模型路径、向量库、LLM 等。
    所有模块通过 `from app.core.config import settings` 读取，不直接 os.getenv。

说明：
    - DATABASE_URL 仍由 session.py 优先读取，这里也声明一份，便于统一查看；
    - 字段名全小写，pydantic-settings 默认按大小写不敏感匹配环境变量。
"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ---------- 数据库 ----------
    database_url: str = ""

    # ---------- 模型路径（项目外） ----------
    embedding_model_dir: str = "/home/bina/model_artifacts/med_qa/bge-large-zh-v1.5"
    model_parameter_dir: str = "/home/bina/model_artifacts/med_qa"

    # ---------- 向量库 ----------
    chroma_dir: str = "/home/bina/model_artifacts/med_qa/chroma"
    chroma_collection: str = "med_qa_chunks"


    # ---------- query ----------
    query_base_model_dir: str = "/home/bina/model_artifacts/med_qa/Qwen2.5_1.5B_Instruct"
    query_lora_dir: str = "/home/bina/model_artifacts/med_qa/query_rewrite_lora"
    query_system_prompt: str = """
    你是一名具备丰富医疗知识的专业医疗助手。你的任务是对用户咨询(query)做出相应改写，使其转化为符合临床规范、语义完整、逻辑通畅、无歧义的医疗查询
    基本规则：
    1.纠错：修正错别字(比如'拉都子'->'腹泻')
    2.精简：剔除'医生你好'、'请问'、'平时要怎么看出来'等无实际医疗意义的语气词、寒暄和口语化废话
    3.术语化：将通俗、不规范的口语日常表达替换为标准的医学术语（比如'大脖子病'->'甲状腺肿'，'肚子胀痛'->'腹胀腹痛')
    4.消歧：对于存在歧义的query应结合上下文修正，使其逻辑通畅，尽量减少误解
    根据以上规则输出改写结果
"""

    # ---------- LLM ----------
    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-chat"
    llm_timeout: int = 60
    llm_max_retries: int = 2

    # ---------- 应用 ----------
    app_env: str = "dev"
    log_level: str = "INFO"

    # ---------- 重排检索 --------
    reranker_model_dir: str = "/home/bina/model_artifacts/med_qa/bge-reranker-base"

    # --------- 分块 ------------
    chunk_size: int = 600
    chunk_overlap: int = 100

    # --------- 嵌入 ------------
    embedding_model_small: str = "/home/bina/model_artifacts/med_qa/bge-small-zh-v1.5"
    embedding_model_large: str = "/home/bina/model_artifacts/med_qa/bge-large-zh-v1.5"
    current_embedding_model: str = "bge-small-zh-v1.5"  # 当前全局使用的模型


settings = Settings()