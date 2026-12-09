-- ============================================================
-- app/db/ddl.sql
--
-- 功能：
--   在 PostgreSQL 中创建 med_qa 项目的 documents 和 chunks 两张表，
--   并建立索引、全文检索、updated_time 自动维护触发器。
--
-- 使用方式：
--   psql -U <user> -d med_qa -f app/db/ddl.sql
--
-- 说明：
--   1. 本脚本使用 PostgreSQL 特性：UUID、JSONB、GIN 索引、plpgsql 触发器。
--      要求 PostgreSQL 13+（gen_random_uuid() 内置；低于 13 需先 CREATE EXTENSION "uuid-ossp"）。
--   2. 不使用数据库外键。chunks.document_id 与 documents.file_id 为逻辑关联，
--      删除文档时由应用层 repository 先删 chunks 再删 documents。
--   3. chunk_type 为 VARCHAR，不设枚举约束；未知类型按 text 处理。
--   4. 脚本可重复执行：表用 IF NOT EXISTS，索引用 IF NOT EXISTS，触发器先 DROP 再 CREATE。
-- ============================================================

-- ---------- 0. updated_time 自动维护函数 ----------
CREATE OR REPLACE FUNCTION set_updated_time()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_time = now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ---------- 1. documents 表 ----------
CREATE TABLE IF NOT EXISTS documents (
    file_id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    file_name       VARCHAR(255) NOT NULL,
    file_size       BIGINT       NOT NULL DEFAULT 0,
    file_hash       VARCHAR(64)  NOT NULL,
    page_count      INTEGER      NOT NULL DEFAULT 0,
    parse_status    VARCHAR(32)  NOT NULL DEFAULT 'pending',
    error_message   TEXT,
    meta            JSONB        NOT NULL DEFAULT '{}'::jsonb,
    upload_time     TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_time    TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_documents_file_hash
    ON documents (file_hash);
CREATE INDEX IF NOT EXISTS idx_documents_parse_status
    ON documents (parse_status);
CREATE INDEX IF NOT EXISTS idx_documents_upload_time
    ON documents (upload_time DESC);
CREATE INDEX IF NOT EXISTS idx_documents_meta
    ON documents USING GIN (meta);

DROP TRIGGER IF EXISTS trg_documents_updated_time ON documents;
CREATE TRIGGER trg_documents_updated_time
BEFORE UPDATE ON documents
FOR EACH ROW EXECUTE FUNCTION set_updated_time();
ALTER TABLE documents ADD COLUMN IF NOT EXISTS file_path VARCHAR(512);

-- ---------- 2. chunks 表 ----------
CREATE TABLE IF NOT EXISTS chunks (
    chunk_id      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id   UUID        NOT NULL,
    chunk_index   INTEGER     NOT NULL,
    chunk_type    VARCHAR(32) NOT NULL DEFAULT 'text',
    content       TEXT        NOT NULL,
    token_count   INTEGER     NOT NULL DEFAULT 0,
    status        VARCHAR(32) NOT NULL DEFAULT 'pending',
    meta          JSONB       NOT NULL DEFAULT '{}'::jsonb,
    created_time  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_time  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 同一文档内 chunk 顺序唯一，防止重复插入
CREATE UNIQUE INDEX IF NOT EXISTS uq_chunks_doc_index
    ON chunks (document_id, chunk_index);

-- 按文档查 chunk（列表、删除、重建）
CREATE INDEX IF NOT EXISTS idx_chunks_document_id
    ON chunks (document_id);

-- 状态查询：补偿任务找 pending / failed
CREATE INDEX IF NOT EXISTS idx_chunks_status
    ON chunks (status);

-- 按类型查（表格 chunk 独立处理）
CREATE INDEX IF NOT EXISTS idx_chunks_type
    ON chunks (chunk_type);

-- meta 查询（按页码、章节、表格标记）
CREATE INDEX IF NOT EXISTS idx_chunks_meta
    ON chunks USING GIN (meta);

-- 全文检索兜底（向量检索之外的关键词召回）
-- 中文场景下 simple 配置按空格切词，效果有限；后续可换 pg_jieba 或由应用层处理。
CREATE INDEX IF NOT EXISTS idx_chunks_content_fts
    ON chunks USING GIN (to_tsvector('simple', content));

DROP TRIGGER IF EXISTS trg_chunks_updated_time ON chunks;
CREATE TRIGGER trg_chunks_updated_time
BEFORE UPDATE ON chunks
FOR EACH ROW EXECUTE FUNCTION set_updated_time();

-- ---------- 3. document_images 表 ----------
CREATE TABLE IF NOT EXISTS document_images (
    image_id      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id   UUID        NOT NULL,
    page_no       INTEGER     NOT NULL,
    file_path     VARCHAR(512) NOT NULL,   -- 磁盘相对路径
    width         INTEGER     NOT NULL DEFAULT 0,
    height        INTEGER     NOT NULL DEFAULT 0,
    caption       TEXT,                    -- 图片注解，初始 NULL，后续可校正
    context_text  TEXT,                    -- 该图上下文（前后页截取）
    meta          JSONB       NOT NULL DEFAULT '{}'::jsonb,
    created_time  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_time  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_document_images_doc ON document_images (document_id);
CREATE INDEX IF NOT EXISTS idx_document_images_page ON document_images (document_id, page_no);
DROP TRIGGER IF EXISTS trg_document_images_updated_time ON document_images;
CREATE TRIGGER trg_document_images_updated_time
BEFORE UPDATE ON document_images
FOR EACH ROW EXECUTE FUNCTION set_updated_time();

-- -------------- 4.chat_messages 表------------------
CREATE TABLE IF NOT EXISTS chat_messages (
    message_id   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id   VARCHAR(64) NOT NULL,       -- 会话 ID，前端生成或后端生成
    role         VARCHAR(16) NOT NULL,        -- 'user' / 'assistant'
    content      TEXT        NOT NULL,
    created_time TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_time TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 按会话查历史（memory 第二轮改写、会话回放）
CREATE INDEX IF NOT EXISTS idx_chat_messages_session_time
    ON chat_messages (session_id, created_time ASC);

DROP TRIGGER IF EXISTS trg_chat_messages_updated_time ON chat_messages;
CREATE TRIGGER trg_chat_messages_updated_time
BEFORE UPDATE ON chat_messages
FOR EACH ROW EXECUTE FUNCTION set_updated_time();
ALTER TABLE chat_messages ADD COLUMN IF NOT EXISTS is_archived BOOLEAN NOT NULL DEFAULT false;

-- ---------- 5.message_meta 表 ----------
CREATE TABLE IF NOT EXISTS message_meta (
    message_id           UUID PRIMARY KEY,              -- 与 chat_messages.message_id 一对一
    semantic_compression TEXT,                          -- 长期记忆的语义压缩
    structured_content   JSONB NOT NULL DEFAULT '{}'::jsonb,  -- 预留：结构化信息（疾病/症状/药物等）
    meta                 JSONB NOT NULL DEFAULT '{}'::jsonb,  -- 其他扩展（改写后 query、chunk_ids 等）
    created_time         TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_time         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_message_meta_structured
    ON message_meta USING GIN (structured_content);
CREATE INDEX IF NOT EXISTS idx_message_meta_meta
    ON message_meta USING GIN (meta);

DROP TRIGGER IF EXISTS trg_message_meta_updated_time ON message_meta;
CREATE TRIGGER trg_message_meta_updated_time
BEFORE UPDATE ON message_meta
FOR EACH ROW EXECUTE FUNCTION set_updated_time();
-- 为 message_meta 表增加 rewritten_query 字段
ALTER TABLE message_meta ADD COLUMN IF NOT EXISTS rewritten_query TEXT;


------------- 6. chat_reports 表 (阶段性医疗档案)-------------
CREATE TABLE IF NOT EXISTS chat_reports (
    report_id     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id    VARCHAR(64) NOT NULL,       -- 所属会话
    report_content TEXT       NOT NULL,       -- 精简的医疗档案报告
    facts_json    JSONB       NOT NULL DEFAULT '{}'::jsonb, -- 提取出的事实关键点（方便后期跳板检索）
    start_time    TIMESTAMPTZ NOT NULL,       -- 本报告涵盖的对话起始时间
    end_time      TIMESTAMPTZ NOT NULL,       -- 本报告涵盖的对话结束时间
    is_archived   BOOLEAN     NOT NULL DEFAULT true, -- 标记为已归档，不再参与短期上下文
    created_time  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 按会话查询报告
CREATE INDEX IF NOT EXISTS idx_chat_reports_session
    ON chat_reports (session_id, created_time DESC);

-- 支持对结构化事实进行 GIN 索引检索
CREATE INDEX IF NOT EXISTS idx_chat_reports_facts
    ON chat_reports USING GIN (facts_json);