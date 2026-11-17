# 模型测试
import os,json
import torch
from tqdm import tqdm
from transformers import AutoModelForCausalLM,AutoTokenizer
from peft import PeftModel
from sentence_transformers import SentenceTransformer
from sklearn.metrics.pairwise import cosine_similarity
import numpy as np
from model_sft import SYSTEM_PROMPT

# 路径配置
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))  # /mnt/e/MED_RAG/query
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)  # /mnt/e/MED_RAG
DATA_DIR = os.path.join(PROJECT_ROOT, "data", "query_data")  # /mnt/e/MED_RAG/data/query_data
MODEL_DIR = os.path.join(PROJECT_ROOT, "models", "Qwen2.5_1.5B_Instruct")  # /mnt/e/MED_RAG/models/Qwen2.5_1.5B_Instruct
LORA_DIR = os.path.join(PROJECT_ROOT, "models", "query_rewrite_lora")

# 测试文件
TEST_FILE = os.path.join(DATA_DIR, "tests.jsonl")
OUTPUT_FILE = os.path.join(DATA_DIR, "test_predictions.jsonl")
RESULTS_FILE = os.path.join(DATA_DIR, "test_metrics.json")




def load_model():
    """加载基础模型和Lora参数（适配器）"""
    print(f"加载基础模型：{MODEL_DIR}")
    tokenizer = AutoTokenizer.from_pretrained(MODEL_DIR,trust_remote_code=True)
    tokenizer.pad_token = tokenizer.eos_token
    tokenizer.padding_side = 'left'

    base_model = AutoModelForCausalLM.from_pretrained(
        MODEL_DIR,
        torch_dtype=torch.float16,
        device_map='auto',
        trust_remote_code=True
    )

    print(f"加载LoRA适配器: {LORA_DIR}")
    model = PeftModel.from_pretrained(base_model, LORA_DIR)
    model.eval()

    return model, tokenizer


def predict(model, tokenizer, user_query, max_new_tokens=128):
    """单条预测"""
    # 构建prompt（与训练时格式一致）
    prompt = (
        f"<|im_start|>system\n{SYSTEM_PROMPT}<|im_end|>\n"
        f"<|im_start|>user\n{user_query}<|im_end|>\n"
        f"<|im_start|>assistant\n"
    )

    inputs = tokenizer(prompt, return_tensors="pt").to(model.device)

    with torch.no_grad():
        outputs = model.generate(
            **inputs,
            max_new_tokens=max_new_tokens,
            do_sample=False,
            eos_token_id=tokenizer.eos_token_id,
            pad_token_id=tokenizer.pad_token_id
        )

    # 提取生成的部分
    input_len = inputs["input_ids"].shape[1]
    generated_tokens = outputs[0][input_len:]
    prediction = tokenizer.decode(generated_tokens, skip_special_tokens=True).strip()

    # 清理可能的残留标记
    prediction = prediction.replace("<|im_end|>", "").strip()

    return prediction


def calculate_semantic_similarity(predictions, references, test_data=None):
    """计算语义相似度"""
    # 加载中文模型
    model = SentenceTransformer("paraphrase-multilingual-MiniLM-L12-v2")

    print("计算文本向量：")
    # 计算embeddings
    pred_embeddings = model.encode(predictions,show_progress_bar=True)
    ref_embeddings = model.encode(references,show_progress_bar=True)

    # 计算余弦相似度
    print("计算余弦相似度：")
    similarities = []
    for pred_emb,ref_emb in zip(pred_embeddings,ref_embeddings):
        sim = cosine_similarity([pred_emb],[ref_emb])[0][0]
        similarities.append(sim)

    # 统计分布
    similarities = np.array(similarities)

    # 找出低质量样本（需要 test_data）
    low_quality_samples = []
    if test_data is not None:
        for i, sim in enumerate(similarities):
            if sim < 0.7:
                low_quality_samples.append({
                    "original": test_data[i]['original'],
                    "reference": references[i],
                    "prediction": predictions[i],
                    "similarity": float(sim)
                })

    return {
        "semantic_similarity_mean": float(np.mean(similarities)),
        "semantic_similarity_median": float(np.median(similarities)),
        "semantic_similarity_std": float(np.std(similarities)),
        "semantic_similarity_min": float(np.min(similarities)),
        "semantic_similarity_max": float(np.max(similarities)),
        "low_similarity_count": int(np.sum(similarities < 0.7)),
        "low_similarity_ratio": float(np.mean(similarities < 0.7)),
        "high_similarity_count": int(np.sum(similarities >= 0.8)),
        "high_similarity_ratio": float(np.mean(similarities >= 0.8)),
        "low_quality_samples": low_quality_samples  # 添加低质量样本
    }


def main():
    # 1.加载模型
    model, tokenizer = load_model()

    # 2.加载测试集数据
    print(f"\n加载测试数据: {TEST_FILE}")
    test_data = []
    with open(TEST_FILE, 'r', encoding='utf-8') as f:
        for line in f:
            if line.strip():
                test_data.append(json.loads(line))
    print(f"共加载{len(test_data)}条测试数据")

    # 3. 批量预测
    print("\n开始预测：")
    predictions = []
    references = []
    results = []

    for item in tqdm(test_data, desc="预测进度："):
        original = item['original']
        reference = item['query_rewrite']

        prediction = predict(model, tokenizer, original)

        predictions.append(prediction)
        references.append(reference)
        results.append({
            "id": item.get('id', ''),
            "original": original,
            "reference": reference,
            "prediction": prediction
        })

    # 4. 保存预测结果
    print(f"\n保存预测结果: {OUTPUT_FILE}")
    with open(OUTPUT_FILE, 'w', encoding='utf-8') as f:
        for item in results:
            f.write(json.dumps(item, ensure_ascii=False) + '\n')

    # 5. 计算指标
    metrics = calculate_semantic_similarity(predictions, references,test_data)
    metrics["total_samples"] = len(predictions)

    # 6.保存低质量样本
    if metrics.get("low_quality_samples"):
        low_quality_file = os.path.join(DATA_DIR, "low_quality_samples.json")
        print(f"\n保存低质量样本: {low_quality_file}")
        with open(low_quality_file, 'w', encoding='utf-8') as f:
            json.dump(metrics["low_quality_samples"], f, ensure_ascii=False, indent=2)
        print(f"共保存 {len(metrics['low_quality_samples'])} 条低质量样本")

    # 打印结果
    print("\n" + "-" * 30)
    print("测试结果:")
    print(f"总样本数:{metrics['total_samples']}")
    print(f"平均相似度:{metrics['semantic_similarity_mean']:.4f} ({metrics['semantic_similarity_mean'] * 100:.2f}%)")
    print(
        f"中位数相似度:{metrics['semantic_similarity_median']:.4f} ({metrics['semantic_similarity_median'] * 100:.2f}%)")
    print(f"标准差:{metrics['semantic_similarity_std']:.4f}")
    print(f"最低相似度:{metrics['semantic_similarity_min']:.4f}")
    print(f"最高相似度:{metrics['semantic_similarity_max']:.4f}")
    print("-" * 50)
    print(f"高质量样本 (>0.8):{metrics['high_similarity_count']}({metrics['high_similarity_ratio'] * 100:.1f}%)")
    print(f"低质量样本 (<0.7):{metrics['low_similarity_count']}({metrics['low_similarity_ratio'] * 100:.1f}%)")
    print("-" * 30)

    # 6. 保存指标
    with open(RESULTS_FILE, 'w', encoding='utf-8') as f:
        json.dump(metrics, f, ensure_ascii=False, indent=2)

    # 7. 打印部分样例
    print("\n样例对比（前5条）:")
    print("-" * 50)

    # 重新加载语义模型用于单条计算
    sim_model = SentenceTransformer("paraphrase-multilingual-MiniLM-L12-v2")

    for i in range(min(5, len(results))):
        item = results[i]

        # 计算该条样本的语义相似度
        pred_emb = sim_model.encode([item['prediction']])
        ref_emb = sim_model.encode([item['reference']])
        sim_score = cosine_similarity(pred_emb, ref_emb)[0][0]

        print(f"\n[{i+1}]原始: {item['original'][:80]}...")
        print(f"标准:{item['reference']}")
        print(f"预测:{item['prediction']}")
        print(f"语义相似度: {sim_score:.4f} ({sim_score * 100:.1f}%)")
        print("-" * 30)

        # 标记质量
        if sim_score >= 0.8:
            print(f"高质量")
        elif sim_score >= 0.7:
            print(f"中等质量")
        else:
            print(f"低质量，需检查")
        print("-" * 40)


    print(f"\n测试完成")
    print(f"预测结果: {OUTPUT_FILE}")
    print(f"评估指标: {RESULTS_FILE}")




if __name__ == "__main__":
    main()