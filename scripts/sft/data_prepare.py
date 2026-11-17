import os
import json
import random

# 参数配置
# 获取根目录
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))  # 得到MED_RAG/query
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)  # 得到MED_RAG
DATA_DIR = os.path.join(PROJECT_ROOT,"data","query_data")  # 指向MED_RAG/data/query_data


# 数据预处理
def prepare_and_split_data():
    raw_file = os.path.join(DATA_DIR,"query_data_v2.txt")
    if not os.path.exists(raw_file):
        raise FileNotFoundError(f"找不到数据文件:{raw_file}")

    items = []
    with open(raw_file,'r',encoding='utf-8') as f:
        for idx,line in enumerate(f,1):
            line = line.strip()
            if not line:
                continue  # 跳过空行
            try:
                item = json.loads(line)
                items.append(item)
            except json.JSONDecodeError as e:
                print(f"发现脏数据，已经跳过第{idx}行:{e}")
                print(f"脏行内容前100字: {line[:100]}")
                print("-" * 50)


    # 数据按照7:2:1被分割成训练集、验证集、测试集
    total = len(items)

    # random.seed(42)
    # random.shuffle(items)

    train_end = int(total*0.7)
    val_end = train_end + int(total*0.2)

    train_data = items[:train_end]
    val_data = items[train_end:val_end]
    test_data = items[val_end:]

    #　创建文件保存路径
    train_file = os.path.join(DATA_DIR,'train.jsonl')
    val_file = os.path.join(DATA_DIR, 'val.jsonl')
    test_file = os.path.join(DATA_DIR, 'tests.jsonl')

    with open(train_file,'w',encoding='utf-8') as f:
        for item in train_data:
            f.write(json.dumps(item,ensure_ascii=False)+'\n')

    with open(val_file,'w',encoding='utf-8') as f:
        for item in val_data:
            f.write(json.dumps(item,ensure_ascii=False)+'\n')

    with open(test_file,'w',encoding='utf-8') as f:
        for item in test_data:
            f.write(json.dumps(item,ensure_ascii=False)+'\n')

    print(f"数据分割完成：训练集数量：{len(train_data)},验证集数量：{len(val_data)},测试集数量：{len(test_data)}")

    with open(train_file, 'r') as f:
        for i in range(3):
            line = f.readline()
            print(f"样本{i+1}: {line[:200]}")


if __name__ == "__main__":
    prepare_and_split_data()

