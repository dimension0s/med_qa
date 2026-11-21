<template>
  <div class="app-container">
    <el-card>
      <template #header>
        <div class="card-header">
          <span>文档解析管理</span>
          <!-- 上传按钮 -->
          <el-upload
            action="/admin/documents/upload"
            :show-file-list="false"
            :on-success="handleUploadSuccess"
            :on-error="handleUploadError"
            accept=".pdf"
          >
            <el-button type="primary" :loading="uploading">上传 PDF 文件</el-button>
          </el-upload>
        </div>
      </template>

      <!-- 文件列表表格 -->
      <el-table v-loading="loading" :data="tableData" style="width: 100%" border>
        <el-table-column prop="file_name" label="文件名" min-width="200" />
        <el-table-column prop="parse_status" label="解析状态" width="120">
          <template #default="{ row }">
            <el-tag :type="getStatusType(row.parse_status)">
              {{ row.parse_status }}
            </el-tag>
          </template>
        </el-table-column>

        <!-- 参数显示列 -->
        <el-table-column label="Chunk 参数" width="140" align="center">
          <template #default="{ row }">
            <div style="font-size: 12px; line-height: 1.5; color: #666">
              <div>Size: {{ row.chunk_size || "全局默认" }}</div>
              <div>
                Overlap:
                {{
                  row.chunk_overlap !== null && row.chunk_overlap !== undefined
                    ? row.chunk_overlap
                    : "全局默认"
                }}
              </div>
            </div>
          </template>
        </el-table-column>

        <el-table-column prop="page_count" label="页数" width="80" align="center" />
        <el-table-column prop="upload_time" label="上传时间" width="180">
          <template #default="{ row }">
            {{ new Date(row.upload_time).toLocaleString() }}
          </template>
        </el-table-column>

        <el-table-column label="操作" width="250" align="center" fixed="right">
          <template #default="{ row }">
            <el-button type="info" link size="small" @click="showParams(row)">查看参数</el-button>
            <el-button type="warning" link size="small" @click="openReingestDialog(row)">
              重新解析
            </el-button>
            <el-button type="primary" link size="small" @click="goToImages(row.file_id)">
              查看图片
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <!-- 弹窗 1：查看参数详情 -->
    <el-dialog v-model="paramsDialogVisible" title="解析参数详情" width="400px">
      <el-descriptions border :column="1">
        <el-descriptions-item label="文件名">
          {{ currentRowData?.file_name }}
        </el-descriptions-item>
        <el-descriptions-item label="Chunk Size">
          <span style="font-size: 15px; font-weight: bold; color: var(--el-color-primary)">
            {{ (currentRowData as any)?.display_size }}
          </span>
          <span
            v-if="(currentRowData as any)?.is_global_size"
            style="margin-left: 8px; font-size: 12px; color: #909399"
          >
            (跟随全局)
          </span>
          <span v-else style="margin-left: 8px; font-size: 12px; color: #e6a23c">(独立设置)</span>
        </el-descriptions-item>
        <el-descriptions-item label="Chunk Overlap">
          <span style="font-size: 15px; font-weight: bold; color: var(--el-color-primary)">
            {{ (currentRowData as any)?.display_overlap }}
          </span>
          <span
            v-if="(currentRowData as any)?.is_global_overlap"
            style="margin-left: 8px; font-size: 12px; color: #909399"
          >
            (跟随全局)
          </span>
          <span v-else style="margin-left: 8px; font-size: 12px; color: #e6a23c">(独立设置)</span>
        </el-descriptions-item>
        <el-descriptions-item label="Embedding 模型">
          全局统一模型 (不可单文件更换)
          <el-tooltip content="Chroma 向量库无法混合不同维度的向量，因此模型只能全局统一替换。">
            <el-icon style="margin-left: 4px; vertical-align: middle; cursor: pointer">
              <InfoFilled />
            </el-icon>
          </el-tooltip>
        </el-descriptions-item>
      </el-descriptions>
    </el-dialog>

    <!-- 弹窗 2：自定义重新解析 -->
    <el-dialog v-model="reingestDialogVisible" title="自定义 Chunk 参数解析" width="500px">
      <el-form :model="reingestForm" label-width="120px">
        <el-alert
          title="注意：留空则使用全局默认参数。仅修改当前文件的切块规则，不影响其他文件。"
          type="info"
          show-icon
          :closable="false"
          style="margin-bottom: 20px"
        />
        <el-form-item label="Chunk Size">
          <el-input-number
            v-model="reingestForm.chunk_size"
            :min="100"
            :max="4000"
            :step="100"
            placeholder="例如 800"
            style="width: 100%"
          />
        </el-form-item>
        <el-form-item label="Chunk Overlap">
          <el-input-number
            v-model="reingestForm.chunk_overlap"
            :min="0"
            :max="1000"
            :step="50"
            placeholder="例如 100"
            style="width: 100%"
          />
        </el-form-item>
        <el-form-item label="Embedding">
          <el-input value="使用全局当前配置" disabled />
        </el-form-item>
      </el-form>
      <template #footer>
        <span class="dialog-footer">
          <el-button @click="reingestDialogVisible = false">取消</el-button>
          <el-button type="warning" :loading="reingesting" @click="confirmReingest">
            确认重新解析
          </el-button>
        </span>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from "vue";
import { useRouter } from "vue-router";
import { ElMessage } from "element-plus";
import { InfoFilled } from "@element-plus/icons-vue";
import axios from "axios";
import { fetchChunkConfig, fetchDocuments, type DocumentItem, type ChunkConfig } from "@/api/admin";

const router = useRouter();

// ========== 表格数据 ==========
const loading = ref(false);
const uploading = ref(false);
const tableData = ref<DocumentItem[]>([]);
const globalChunkConfig = ref<ChunkConfig>({ chunk_size: 800, chunk_overlap: 100 });

const getStatusType = (status: string) => {
  const map: Record<string, string> = {
    pending: "info",
    parsing: "warning",
    cleaned: "primary",
    chunked: "warning",
    embedded: "success",
    failed: "danger",
  };
  return map[status] || "info";
};

const loadData = async () => {
  loading.value = true;
  try {
    const res = await fetchDocuments({ page: 1, size: 20 });
    tableData.value = res.data.items;
  } catch {
    ElMessage.error("获取文件列表失败");
  } finally {
    loading.value = false;
  }
};

// ========== 上传 ==========
const handleUploadSuccess = () => {
  ElMessage.success("上传成功，后台正在解析...");
  uploading.value = false;
  loadData();
};

const handleUploadError = () => {
  ElMessage.error("上传失败");
  uploading.value = false;
};

// ========== 跳转图片页 ==========
const goToImages = (fileId: string) => {
  router.push(`/admin/documents/${fileId}/images`);
};

// ========== 查看参数弹窗 ==========
const paramsDialogVisible = ref(false);
const currentRowData = ref<any>(null);

const showParams = (row: DocumentItem) => {
  const actualSize =
    row.chunk_size !== null && row.chunk_size !== undefined
      ? row.chunk_size
      : globalChunkConfig.value.chunk_size;

  const actualOverlap =
    row.chunk_overlap !== null && row.chunk_overlap !== undefined
      ? row.chunk_overlap
      : globalChunkConfig.value.chunk_overlap;

  currentRowData.value = {
    ...row,
    display_size: actualSize,
    display_overlap: actualOverlap,
    is_global_size: row.chunk_size === null || row.chunk_size === undefined,
    is_global_overlap: row.chunk_overlap === null || row.chunk_overlap === undefined,
  };
  paramsDialogVisible.value = true;
};

// ========== 自定义解析弹窗 ==========
const reingestDialogVisible = ref(false);
const reingesting = ref(false);
const currentReingestFileId = ref("");

const reingestForm = ref({
  chunk_size: undefined as number | undefined,
  chunk_overlap: undefined as number | undefined,
});

const openReingestDialog = (row: DocumentItem) => {
  currentReingestFileId.value = row.file_id;
  reingestForm.value = {
    chunk_size: row.chunk_size || undefined,
    chunk_overlap:
      row.chunk_overlap !== null && row.chunk_overlap !== undefined ? row.chunk_overlap : undefined,
  };
  reingestDialogVisible.value = true;
};

const confirmReingest = async () => {
  reingesting.value = true;
  try {
    const payload = {
      chunk_size: reingestForm.value.chunk_size,
      chunk_overlap: reingestForm.value.chunk_overlap,
    };
    await axios.post(`/admin/documents/${currentReingestFileId.value}/reingest`, payload);
    ElMessage.success("解析指令已发送，请稍后刷新列表查看状态");
    reingestDialogVisible.value = false;
    loadData();
  } catch {
    ElMessage.error("重新解析失败");
  } finally {
    reingesting.value = false;
  }
};

// ========== 初始化 ==========
onMounted(async () => {
  // 并发请求，提升加载速度
  try {
    const res = await fetchChunkConfig();
    globalChunkConfig.value = res.data;
  } catch (error) {
    console.error("获取全局参数失败", error);
  }
  await loadData();
});
</script>

<style scoped>
.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
</style>
