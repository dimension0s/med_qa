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