import os
import torch
from datasets import Dataset,load_dataset
from transformers import (AutoModelForCausalLM,AutoTokenizer,BitsAndBytesConfig,TrainingArguments)
from peft import LoraConfig,TaskType
from data_prepare import SCRIPT_DIR,PROJECT_ROOT,DATA_DIR
from trl import SFTTrainer, SFTConfig  # 添加 SFTConfig

# 参数配置
# model_name = 'Qwen/Qwen2.5-1.5B-Instruct'  # Qwen/Qwen2.5-7B-Instruct
MODEL_DIR = os.path.join(PROJECT_ROOT,'models','Qwen2.5_1.5B_Instruct')
OUTPUT_DIR = os.path.join(PROJECT_ROOT,'models',"query_rewrite_lora")  # 保存模型训练权重
SYSTEM_PROMPT = """
    你是一名具备丰富医疗知识的专业医疗助手。你的任务是对用户咨询(query)做出相应改写，使其转化为符合临床规范、语义完整、逻辑通畅、无歧义的医疗查询
    基本规则：
    1.纠错：修正错别字(比如'拉都子'->'腹泻')
    2.精简：剔除'医生你好'、'请问'、'平时要怎么看出来'等无实际医疗意义的语气词、寒暄和口语化废话
    3.术语化：将通俗、不规范的口语日常表达替换为标准的医学术语（比如'大脖子病'->'甲状腺肿'，'肚子胀痛'->'腹胀腹痛')
    4.消歧：对于存在歧义的query应结合上下文修正，使其逻辑通畅，尽量减少误解
    
    根据以上规则输出改写结果
"""

def formatting_prompts_func(examples):
    """将数据包装成Qwen标准的ChatML多轮对话格式"""
    output_texts = []
    originals = examples['original']
    rewrites = examples['query_rewrite']

    for original, rewrite in zip(originals, rewrites):
        # 严格对齐Qwen2.5-Instruct的标准对话模版
        text = (
            f"<|im_start|>system\n{SYSTEM_PROMPT}<|im_end|>\n"
            f"<|im_start|>user\n{original}<|im_end|>\n"
            f"<|im_start|>assistant\n{rewrite}<|im_end|>\n"
        )
        output_texts.append(text)
    return {"text":output_texts}


# 主训练流程
def main():
    # 1.加载切分数据并转换为huggingFace Dataset
    train_raw = os.path.join(DATA_DIR,'train.jsonl')
    val_raw = os.path.join(DATA_DIR, 'val.jsonl')

    # 同时加载训练集和验证集分支
    raw_datasets = load_dataset('json',data_files={
        'train':train_raw,
        'validation':val_raw
    })

    # 分别拉出对应的分支并映射到ChatML模板
    # 注意：因为formatting_prompts_func里用了zip()，需要配合batched=True
    train_dataset = raw_datasets['train'].map(formatting_prompts_func,batched=True)
    val_dataset = raw_datasets['validation'].map(formatting_prompts_func,batched=True)

    # 调试
    sample = train_dataset[0]
    print("=" * 50)
    print("样本格式检查:")
    print(sample['text'][:500])  # 打印前500个字符
    print("=" * 50)
    # 检查数据集规模是否足够
    # unique_originals = set(train_dataset['input_text'])
    # print(f"唯一original数量: {len(unique_originals)} / {len(train_dataset)}")

    # 2.配置4-bit量化降低显存(QLoRA)
    bnb_config = BitsAndBytesConfig(
        load_in_4bit=True,  # 压缩权重参数，用4位表达
        bnb_4bit_quant_type='nf4',  # 正态分布压缩
        bnb_4bit_compute_dtype=torch.float16,  # 计算时临时解压为fp16
        bnb_4bit_use_double_quant=True  # 双重量化，系数压缩
    )

    # 3.加载Base模型与分词器
    print(f"正在加载基础模型：{MODEL_DIR}")
    tokenizer = AutoTokenizer.from_pretrained(MODEL_DIR,trust_remote_code=True)
    tokenizer.pad_token = tokenizer.eos_token
    tokenizer.padding_side = 'right'  # 训练时通常采用右填充

    model = AutoModelForCausalLM.from_pretrained(
        MODEL_DIR,
        quantization_config=bnb_config,
        device_map = 'auto', # 自动挂载到本地GPU
        trust_remote_code=True
    )

    # 4.配置LoRA(低秩适应)旁路参数
    # 以下参数为经典搭配，为最具性价比的微调甜点位：sweet spot
    peft_config = LoraConfig(
        r=8,  # 将巨型矩阵拆分为低秩矩阵分解，中间通道大小为8，参数量骤减
        lora_alpha=16,  # 缩放系数(alpha/r=16/8=2):将模型学到的权重2倍放大。能够让模型在刚开始训练时学习率收敛得更平稳
        # 覆盖全量注意力与FFN层
        # "q_proj", "k_proj", "v_proj", "o_proj"：代表自注意力机制。让模型理解文字之间的上下文逻辑
        # "gate_proj", "up_proj", "down_proj"：代表模型的FFN（前馈神经网络），负责存储和联想医学知识
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
        lora_dropout=0.1, # 10%的随机丢弃，不让模型死记硬背，允许10%的超出常规的表达
        # 偏置项参数，拒绝多余的偏置优化，在训练期间，原模型和 LoRA 所有的bias完全不参与更新。尽力精简需要计算梯度的参数总量，防止OOM
        bias='none',
        # 声明训练类型：Causal LM（因果语言模型）
        task_type=TaskType.CAUSAL_LM
    )

    # 5.训练超参数设置（针对消费级显卡优化）
    training_args = SFTConfig(
        output_dir= OUTPUT_DIR,
        per_device_train_batch_size=2,  # 显存小选2，通过梯度累加代偿
        # 梯度累加步数，每计算8条数据的梯度后更新一次模型权重
        gradient_accumulation_steps=4,  # 等效batch size=2*4=8
        learning_rate=5e-5,  # 初始学习率，默认学习率为5e-5
        logging_strategy='steps',  # 按照步数打印日志
        logging_steps=10,  # 每隔10个Step，就在终端打印一行日志

        num_train_epochs=3,   # 总训练轮数，跑3轮足够收敛
        eval_strategy='epoch',  # 每轮跑完在验证集上算一次Loss
        save_strategy='epoch', # 跑一轮保存权重
        save_total_limit=2,
        load_best_model_at_end=True,  # 加载最佳模型
        metric_for_best_model="eval_loss",  # 用验证损失判断好坏
        greater_is_better=False,  # 损失越小越好
        lr_scheduler_type="cosine",  # 余弦学习率衰减策略（不是余弦相似度，而是余弦函数曲线）
        # warmup_ratio=0.03,  # 热身步数比例，让学习率温和地线性爬升到2e-4（初始学习率）
        warmup_steps=50,
        bf16=True,  # 开启半精度加速，混合精度训练
        # overwrite_output_dir=True,  # 新版本中没有这个参数
        report_to="none", # 关闭wandb等线上三方上报,将日志输出到标准终端控制台
        # SFTConfig特有参数
        dataset_text_field = "text", # 指定数据集文本字段
        max_length=512,  # 指定最大序列长度
    )

    # 6.使用TRL的SFTTrainer一键托管训练
    trainer = SFTTrainer(
        model=model,
        train_dataset=train_dataset,
        eval_dataset=val_dataset,
        peft_config=peft_config,
        # dataset_text_field = 'text',

        args=training_args
    )
    print("开始训练...")
    # 检查是否有已保存的checkpoint
    has_checkpoint = False
    if os.path.exists(OUTPUT_DIR):
        checkpoint_dirs = [d for d in os.listdir(OUTPUT_DIR) if d.startswith("checkpoint-")]
        has_checkpoint = len(checkpoint_dirs) > 0
    if has_checkpoint:
        print("检测到已有checkpoint，从断点继续训练")
        trainer.train(resume_from_checkpoint=True)
    else:
        print("从头开始训练")
        trainer.train()

    # 可以基于原来的epoch数量继续训练，不会覆盖之前的结果。但是如果之前没有训练过，那么不能用，用第二行代码
    # trainer.train(resume_from_checkpoint=True)
    # trainer.train()  # 用于从头开始训练

    # 7.保存训练好的LoRA适配器权重
    print(f"训练完成，最佳指标为：{training_args.metric_for_best_model}，LoRA权重保存至：{OUTPUT_DIR}")
    trainer.model.save_pretrained(OUTPUT_DIR)
    tokenizer.save_pretrained(OUTPUT_DIR)


if __name__ == "__main__":
    main()






