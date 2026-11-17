# 文档分块策略设计
# 从数据库(med_rag.db)中调取已经清洗后的数据（比如pdf文件）
import json,uuid,re
from langchain_text_splitters import RecursiveCharacterTextSplitter
from database import SessionLocal,RefinedPage,RetrievalChunk,FileMeta # 统一使用SQLAlchemy Session


class MedicalChunker:
    def __init__(self,chunk_size=500,chunk_overlap=50):
        # 1.递归字符分割
        # 优先级：段落（\n\n）> 换行(\n) > 句号(。) > 空格
        self.recursive_splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            separators=["\n\n", "\n", "。", "！", "？", "；", " ", ""]
        )

    def split_by_recursive(self,text):
        """递归分块：最常用，适合多数教材正文"""
        return self.recursive_splitter.split_text(text)


def process_file_chunks(file_id, strategy="recursive", chunk_size=500, chunk_overlap=50):
    """
    针对特定文件进行分块处理。
    如果该文件已存在分块，则先删除旧分块，实现配置覆盖。
    """
    db = SessionLocal()
    try:
        # 1. 检查文件是否存在
        file_info = db.query(FileMeta).filter(FileMeta.file_id == file_id).first()
        if not file_info:
            print(f"ERROR: 未找到 file_id 为 {file_id} 的文件")
            return False

        # 2. 【关键】清理旧数据：删除该文件下所有页面关联的旧分块
        # 这样你调整 chunk_size 后再次运行，就不会产生重复数据
        db.query(RetrievalChunk).filter(
            RetrievalChunk.parent_page_id.in_(
                db.query(RefinedPage.id).filter(RefinedPage.file_id == file_id)
            )
        ).delete(synchronize_session=False)

        # 3. 获取该文件所有已清洗的页面
        raw_pages = db.query(RefinedPage).filter(RefinedPage.file_id == file_id).order_by(RefinedPage.page_num).all()

        # 提前获取文件路径，避免在循环中重复查询
        current_file_path = file_info.file_path

        chunker = MedicalChunker(chunk_size=chunk_size, chunk_overlap=chunk_overlap)
        print(f"正在对文件 [{file_info.file_name}] 进行重新分块 (Size:{chunk_size}, Overlap:{chunk_overlap})...")

        total_chunks = 0
        for page in raw_pages:
            content = page.content
            if not content or len(content) < 10:
                continue

            # 执行分块策略
            sub_chunks = chunker.split_by_recursive(content)

            # 4. 存入 RetrievalChunk
            for i, sub_content in enumerate(sub_chunks):
                parent_meta = json.loads(page.metadata_json) if page.metadata_json else {}
                new_meta = parent_meta.copy()
                new_meta.update({
                    'chunk_index': i,
                    'parent_page_id': page.id,
                    'file_name': page.file_name,
                    'page_num': page.page_num,
                    'file_path': current_file_path,  # 必须写入路径！
                    # 'path': current_file_path,  # 建议同时存一个 'path' 键作为冗余，兼容旧代码
                    'strategy': strategy,
                    'params': f"{chunk_size}/{chunk_overlap}"  # 记录参数以便追溯
                })

                new_chunk = RetrievalChunk(
                    id=str(uuid.uuid4()),
                    parent_page_id=page.id,
                    content=sub_content,
                    metadata_json=json.dumps(new_meta, ensure_ascii=False),
                    verified=0  # 重新分块后需要重新检查
                )
                db.add(new_chunk)
                total_chunks += 1

        # 5. 更新文件状态（可选：如果需要前端显示状态变化）
        # file_info.status = 2 # 设为已校正/待索引状态

        db.commit()
        print(f"DEBUG: 文件 [{file_info.file_name}] 分块完成，生成 {total_chunks} 个新分块。")
        return True

    except Exception as e:
        db.rollback()
        print(f"ERROR: 分块处理失败: {e}")
        return False
    finally:
        db.close()









