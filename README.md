# Med QA - 基于医疗领域的 RAG 智能问答系统

Med QA 是一个面向医疗垂直领域的全栈检索增强生成（RAG）智能问答系统。系统不仅支持精准的医疗知识问答与文献溯源，还配套了完善的开发者后台，支持知识库管理、参数动态配置与图片多模态人工校正。

## 🌟 核心功能

### 核心 RAG 引擎
- **Query 改写与融合**：自构建 5000 条医疗领域数据集，基于 LoRA 微调 Qwen2.5-1.5B，结合多轮历史对话进行二次改写，显著降低无效检索。
- **多意图识别与动态 Prompt 路由**：精准识别 10 种医疗意图（如急救、用药、症状），动态切换回答模板，提升用户体验。
- **三级分层智能记忆机制**：突破 LLM 上下文限制，自研多级记忆流。底层通过异步双轨静默提取语义摘要与结构化 JSON；中层基于滑窗定期生成“时间线消解”后的事实报告；上层通过 LLM 裁判与时间窗口过滤，实现跨话题历史细节的精准跳板检索。
- **混合检索与重排**：向量语义检索（Chroma） + BM25 关键词检索，利用 RRF 算法融合，并经 BGE-Reranker 进行 Cross-Encoder 重排。
- **流式输出与溯源**：基于 SSE 流式打字机输出，支持答案末尾展示引用的文献资料卡片。

### 开发者运营后台
- **文档管理**：支持 PDF 上传、自动解析、状态监控（待处理/解析中/已嵌入）。
- **精细化参数配置**：支持全局配置 Chunk 参数与 Embedding 模型；支持单文件独立的 Chunk 参数覆盖，适配不同医疗文献排版。
- **多模态数据校正**：自动提取 PDF 内嵌图片与上下文，提供可视化界面供人工修正图片描述（Caption），辅助多模态问答。

## 🛠️ 技术栈

- **后端**：Python 3.11, FastAPI, SQLAlchemy, Pydantic
- **前端**：Vue 3, Vite, TypeScript, Element Plus, Pinia
- **大模型与 NLP**：DeepSeek API, Qwen2.5-1.5B (LoRA SFT), BGE-Small/Large (Embedding), BGE-Reranker (重排), PyMuPDF (PDF解析)
- **数据库**：PostgreSQL (业务与结构化数据), ChromaDB (向量检索库)

## 🏗️ 架构图

```text
┌──────────────────────┐        ┌──────────────────────┐
│   User Chat UI       │        │   Admin Dashboard    │
│   (Vue 3 + SSE)      │        │   (Vue 3 + Element)  │
└──────────┬───────────┘        └──────────┬───────────┘
           │                               │
           ▼                               ▼
┌─────────────────────────────────────────────────────┐
│                   FastAPI Backend                   │
│  ┌──────────────┐  ┌──────────────┐  ┌───────────┐  │
│  │ Query Rewrite│  │ Intent Route │  │ Memory    │  │
│  │ (LoRA Model) │  │ (Prompt Eng) │  │ (Short/L) │  │
│  └──────┬───────┘  └──────┬───────┘  └─────┬─────┘  │
│         └─────────────────┼────────────────┘        │
│                           ▼                         │
│  ┌──────────────────────────────────────────────┐   │
│  │          Hybrid Search (Vector + BM25)       │   │
│  │               RRF + Reranker                 │   │
│  └────────────────────┬─────────────────────────┘   │
└───────────────────────┼─────────────────────────────┘
                        │
       ┌────────────────┴────────────────┐
       ▼                                 ▼
┌──────────────┐                  ┌──────────────┐
│  PostgreSQL  │                  │  ChromaDB    │
│ (Chunks/Log) │                  │  (Vectors)   │
└──────────────┘                  └──────────────┘
```

## 🚀 快速启动

### 1. 后端启动

请确保已安装 PostgreSQL 和 Python 3.11+，并在项目根目录下操作：

```bash
# 激活虚拟环境
conda activate rag_base_med

# 安装依赖
pip install -e ".[dev]"

# 配置环境变量（请在 .env 中填入你的 DEEPSEEK_API_KEY 和数据库密码）
cp .env.example .env

# 初始化数据库
psql -h localhost -U med_user -d med_qa -f app/db/ddl.sql

# 启动服务
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

*(API 文档自动生成于 `http://localhost:8000/docs`)*

### 2. 前端启动

进入前端目录：

```bash
cd frontend

# 安装依赖
pnpm install

# 启动开发服务器
pnpm run dev
```

- **用户聊天界面**：`http://localhost:3000/#/user-chat`
- **开发者后台**：`http://localhost:3000/#/admin/documents`

## 📁 目录结构简述

- `app/`: FastAPI 后端核心代码（API、模块、数据库、Pipeline）
- `frontend/`: Vue 3 前端代码（用户端、管理端）
- `scripts/`: 独立测试与校验脚本
- `data/`: 本地文件存储（PDF原文、提取的图片）
- `model_parameter/`: 本地模型权重配置（通过 `.env` 配置绝对路径）
