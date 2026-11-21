<template>
  <div class="app-container">
    <el-card>
      <template #header>
        <div class="card-header">
          <span>全局参数与应用</span>
        </div>
      </template>

      <el-alert
        title="修改全局配置后，需要点击下方按钮执行“全局重建”才能对已上传的文档生效。"
        type="info"
        show-icon
        class="mb-4"
        :closable="false"
      />

      <!-- 1. 全局 Chunk 配置 -->
      <h3>1. 文档切块 (Chunk) 全局配置</h3>
      <el-form :model="form" label-width="120px" style="max-width: 500px; margin-top: 20px">
        <el-form-item label="Chunk Size">
          <el-input-number
            v-model="form.chunk_size"
            :min="100"
            :max="4000"
            :step="100"
            style="width: 100%"
          />
          <div class="form-tip">单块文本的目标字符长度（建议 600 ~ 1200）</div>
        </el-form-item>

        <el-form-item label="Chunk Overlap">
          <el-input-number
            v-model="form.chunk_overlap"
            :min="0"
            :max="1000"
            :step="50"
            style="width: 100%"
          />
          <div class="form-tip">相邻块之间的重叠字符数，避免上下文断裂（建议 100 ~ 200）</div>
        </el-form-item>

        <el-form-item>
          <el-button type="primary" :loading="saving" @click="handleSave">
            保存 Chunk 参数
          </el-button>
          <el-button @click="loadConfig">重置</el-button>
        </el-form-item>
      </el-form>

      <el-divider />

      <!-- 2. 全局 Embedding 配置 -->
      <h3>2. Embedding 模型全局配置</h3>
      <el-form
        :model="embeddingForm"
        label-width="120px"
        style="max-width: 500px; margin-top: 20px"
      >
        <el-form-item label="选择模型">
          <el-select v-model="embeddingForm.model_name" style="width: 100%">
            <el-option label="BGE Small (512维，速度快)" value="bge-small-zh-v1.5" />
            <el-option label="BGE Large (1024维，精度高)" value="bge-large-zh-v1.5" />
          </el-select>
          <div class="form-tip">
            若切换维度（如 512 转 1024），旧向量将失效，必须执行下方全局重建
          </div>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="savingEmbedding" @click="handleSaveEmbedding">
            保存模型配置
          </el-button>
        </el-form-item>
      </el-form>

      <el-divider />

      <!-- 3. 全局应用操作区 -->
      <h3>3. 应用全局配置（重建库）</h3>
      <div class="danger-zone">
        <p class="danger-text">
          注意：重建会清空所有文档的旧文本向量（Chunks和Chroma），并保留所有图片与人工校正标注。
        </p>
        <div style="display: flex; gap: 20px; margin-top: 15px">
          <el-button
            type="warning"
            size="large"
            :loading="reingestingChunk"
            @click="handleReingestAllChunk"
          >
            仅应用新 Chunk 参数 (全库)
          </el-button>
          <el-button
            type="danger"
            size="large"
            :loading="reingestingEmbedding"
            @click="handleReingestAllEmbedding"
          >
            应用新 Embedding 模型 (全库)
          </el-button>
        </div>
      </div>

      <el-divider />

      <div class="tips">
        <h4>💡 提示</h4>
        <p>
          1. 如果您只想调整某一份特定文件的 Chunk 参数（不影响其他文件），请前往
          <strong>文件管理</strong>
          页面，点击该文件右侧的
          <strong>“重新解析”</strong>
          按钮进行单独覆盖。
        </p>
        <p>2. 修改模型只能在这里统一进行，因为 Chroma 向量库无法容纳不同维度的混合向量。</p>
      </div>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import axios from "axios";
import { fetchChunkConfig, updateChunkConfig } from "@/api/admin";

// ========== Chunk 配置 ==========
const form = ref({
  chunk_size: 800,
  chunk_overlap: 100,
});
const saving = ref(false);

const loadConfig = async () => {
  try {
    const res = await fetchChunkConfig();
    form.value = res.data;
  } catch {
    ElMessage.error("获取 Chunk 配置失败");
  }
};

const handleSave = async () => {
  saving.value = true;
  try {
    await updateChunkConfig(form.value);
    ElMessage.success("Chunk 参数已保存");
  } catch {
    ElMessage.error("保存配置失败");
  } finally {
    saving.value = false;
  }
};

// ========== Embedding 配置 ==========
const embeddingForm = ref({ model_name: "bge-small-zh-v1.5" });
const savingEmbedding = ref(false);

const loadEmbeddingConfig = async () => {
  try {
    const res = await axios.get("/admin/config/embedding");
    embeddingForm.value = res.data;
  } catch {
    ElMessage.error("获取模型配置失败");
  }
};

const handleSaveEmbedding = async () => {
  savingEmbedding.value = true;
  try {
    await axios.put("/admin/config/embedding", embeddingForm.value);
    ElMessage.success("Embedding 模型配置已保存");
  } catch {
    ElMessage.error("保存失败");
  } finally {
    savingEmbedding.value = false;
  }
};

// ========== 全局重建操作 ==========
const reingestingChunk = ref(false);
const reingestingEmbedding = ref(false);

const handleReingestAllChunk = async () => {
  try {
    await ElMessageBox.confirm(
      "确定要使用最新的全局 Chunk 参数重新解析所有文件吗？\n\n注意：单文件之前自定义的 Chunk 参数将被重置为全局参数。",
      "确认执行",
      { type: "warning" },
    );
    reingestingChunk.value = true;
    ElMessage.info("正在全库重建中，请耐心等待...");
    await axios.post("/admin/documents/reingest_chunk_all");
    ElMessage.success("全局 Chunk 重建完成！");
  } catch (e) {
    if (e !== "cancel") ElMessage.error("执行失败");
  } finally {
    reingestingChunk.value = false;
  }
};

const handleReingestAllEmbedding = async () => {
  try {
    await ElMessageBox.confirm("更换模型会彻底清空旧向量并按新维度重建，确定执行吗？", "严重警告", {
      type: "error",
    });
    reingestingEmbedding.value = true;
    ElMessage.info("正在全库重新嵌入中，请耐心等待...");
    await axios.post("/admin/documents/reingest_embedding_all");
    ElMessage.success("全局 Embedding 重建完成！");
  } catch (e) {
    if (e !== "cancel") ElMessage.error("执行失败");
  } finally {
    reingestingEmbedding.value = false;
  }
};

onMounted(() => {
  loadConfig();
  loadEmbeddingConfig();
});
</script>

<style scoped>
.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 18px;
  font-weight: bold;
}
.mb-4 {
  margin-bottom: 20px;
}
h3 {
  margin-bottom: 10px;
  color: #303133;
}
.form-tip {
  width: 100%;
  margin-top: 4px;
  font-size: 12px;
  line-height: 1.4;
  color: #909399;
}
.danger-zone {
  padding: 16px;
  margin-top: 15px;
  background-color: #fef0f0;
  border: 1px solid #fde2e2;
  border-radius: 8px;
}
.danger-text {
  margin: 0;
  font-size: 13px;
  font-weight: 500;
  color: #f56c6c;
}
.tips {
  font-size: 14px;
  line-height: 1.8;
  color: #606266;
}
.tips h4 {
  margin: 0 0 10px 0;
  color: #303133;
}
</style>
