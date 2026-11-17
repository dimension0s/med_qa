# 数据清洗，清洗后放到数据库存储
import fitz,os,uuid,json,re.
from database import RefinedPage,MediaAsset


exclude_keywords = ["本章数字资源","本章思维导图"]
def is_valid_line(line):
    """行极过滤逻辑"""
    line = line.strip()
    if len(line)< 4: return False
    if any(kw in line for kw in exclude_keywords): return False
    if re.match(r'^\d+$', line): return False
    return True

def clean_page_text(page):
    """对单页文本进行清洗，用于存储纯文本块"""
    raw_text = page.get_text("text")
    lines = raw_text.split('\n')
    filtered_lines = [l.strip() for l in lines if is_valid_line(l)]
    return "\n".join(filtered_lines)


# 1.文本粗清洗入库
def process_text_only(db, pdf_path, file_id):
    """:模块1：仅负责文本提取与初步清洗入库"""
    doc = fitz.open(pdf_path)
    file_name = os.path.basename(pdf_path)
    page_count = len(doc)

    try:
        # 清理旧数据：如果之前清洗过，先删除该文件的旧页面记录（防止重复）
        db.query(RefinedPage).filter(RefinedPage.file_id == file_id).delete()

        for page_num in range(page_count):
            page = doc[page_num]
            raw_text = page.get_text("text")
            cleaned_content = clean_page_text(page)  # 调用你原有的过滤逻辑

            new_page = RefinedPage(
                id=str(uuid.uuid4()),
                file_id=file_id,
                file_name=file_name,
                page_num=page_num + 1,
                content=cleaned_content,
                raw_content=raw_text,
                metadata_json=json.dumps({"page": page_num + 1}, ensure_ascii=False),
                verified=0
            )
            db.add(new_page)

        # 更新文件状态标识
        # file_meta = db.query(FileMeta).filter(FileMeta.file_id == file_id).first()
        # if file_meta: file_meta.is_cleaned = 1

        db.commit()
        print(f"DEBUG: 文档文本清洗完毕。共处理 {page_count} 页。")
        return page_count
    except Exception as e:
        db.rollback()
        raise e
    finally:
        doc.close()

# 2.图像提取入库
def process_images_only(db, pdf_path, file_id):
    """模块2:仅负责：图像提取与上下文关联入库"""
    doc = fitz.open(pdf_path)
    file_name = os.path.basename(pdf_path)
    img_save_dir = os.path.join("static", "medical_images")
    os.makedirs(img_save_dir, exist_ok=True)

    img_count = 0
    page_count = len(doc)

    try:
        # 清理旧数据：防止重复执行导致图片记录堆积
        db.query(MediaAsset).filter(MediaAsset.file_id == file_id).delete()

        # 预先获取所有页面的清洗后文本，用于图像上下文关联
        # 注意：这里依赖 clean_page_text，即使不运行“文档清洗”模块也能独立运行
        all_pages_content = [clean_page_text(page) for page in doc]

        for page_num in range(page_count):
            page = doc[page_num]
            image_list = page.get_images(full=True)

            for img_index, img in enumerate(image_list):
                xref = img[0]
                base_image = doc.extract_image(xref)

                # 尺寸过滤
                if base_image["width"] < 150 or base_image["height"] < 150:
                    continue

                img_id = str(uuid.uuid4())
                img_path = os.path.join(img_save_dir, f"{img_id}.{base_image['ext']}")

                with open(img_path, "wb") as f:
                    f.write(base_image['image'])

                # 提取上下文逻辑保持不变
                prev_c = all_pages_content[page_num - 1] if page_num > 0 else ""
                curr_c = all_pages_content[page_num]
                next_c = all_pages_content[page_num + 1] if page_num < page_count - 1 else ""
                combined_context = f"{prev_c[-300:]}\n[本页开始]\n{curr_c}\n[本页结束]\n{next_c[:300]}"

                new_asset = MediaAsset(
                    id=img_id,
                    file_id=file_id,
                    file_name=file_name,
                    file_path=img_path,
                    caption="******",  # 初始等待校正
                    metadata_json=json.dumps({
                        "page": page_num + 1,
                        "original_context": combined_context
                    }, ensure_ascii=False)
                )
                db.add(new_asset)
                img_count += 1

        # 更新文件状态标识
        # file_meta = db.query(FileMeta).filter(FileMeta.file_id == file_id).first()
        # if file_meta: file_meta.is_image_processed = 1

        db.commit()
        print(f"DEBUG: 图像提取完毕。共处理 {img_count} 张图片。")
        return img_count
    except Exception as e:
        db.rollback()
        raise e
    finally:
        doc.close()





