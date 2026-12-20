<template>
  <div class="app-container">
    <el-page-header title="返回文件列表" @back="goBack">
      <template #content>
        <span class="text-large font-600 mr-3">图片标注修正</span>
      </template>
    </el-page-header>

    <el-row :gutter="20" class="mt-4">
      <!-- 左侧：图片列表与预览 -->
      <el-col :span="8">
        <el-card class="image-list-card" shadow="never">
          <template #header>
            <div class="card-header">
              <span>该文档共 {{ imageList.length }} 张图片</span>
            </div>
          </template>
          <div class="image-scroll-container">
            <div
              v-for="img in imageList"
              :key="img.image_id"
              class="image-thumb"
              :class="{ active: currentImage?.image_id === img.image_id }"
              @click="selectImage(img)"
            >
              <el-image
                :src="getImageUrl(img.file_path)"
                fit="contain"
                style="width: 100%; height: 100px; background: #f5f7fa"
                lazy
              />
              <div class="thumb-footer">
                <span>第 {{ img.page_no }} 页</span>
                <el-tag v-if="img.caption" type="success" size="small">已标注</el-tag>
                <el-tag v-else type="info" size="small">未标注</el-tag>
              </div>
            </div>
          </div>
        </el-card>
      </el-col>

      <!-- 右侧：上下文与修正表单 -->
      <el-col :span="16">
        <el-card v-if="currentImage" shadow="never" class="detail-card">
          <template #header>
            <div class="card-header">
              <span>第 {{ currentImage.page_no }} 页 - 图片详情</span>
            </div>
          </template>

          <div class="image-preview-large">
            <el-image
              :src="getImageUrl(currentImage.file_path)"
              :preview-src-list="[getImageUrl(currentImage.file_path)]"
              fit="contain"
              style="width: 100%; max-height: 400px"
            />
          </div>

          <el-divider content-position="left">图片上下文参考 (Context)</el-divider>
          <div class="context-box">
            {{ currentImage.context_text || "无上下文信息" }}
          </div>

          <el-divider content-position="left">人工修正注解 (Caption)</el-divider>
          <el-input
            v-model="editCaption"
            type="textarea"
            :rows="4"
            placeholder="请结合上方上下文，输入该图片的精准医学描述..."
          />

          <div class="submit-action">
            <el-button type="primary" size="large" :loading="saving" @click="handleSave">
              保存修正
            </el-button>
          </div>
        </el-card>

        <el-empty v-else description="请从左侧选择一张图片进行标注" />
      </el-col>
    </el-row>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage } from "element-plus";
import { fetchDocumentImages, updateImageCaption, type ImageItem } from "@/api/admin";

const route = useRoute();
const router = useRouter();
const fileId = route.params.fileId as string;

const imageList = ref<ImageItem[]>([]);
const currentImage = ref<ImageItem | null>(null);
const editCaption = ref("");
const saving = ref(false);

// 拼接图片访问路径（走 Vite 代理的 /media）
const getImageUrl = (filePath: string) => {
  // 数据库里存的是 data/images/xxx/xxx.png
  // 后端挂载的是 /media/images -> data/images
  // 所以需要把 data/images 替换成 /media/images
  if (!filePath) return "";
  // 1.提取文件名（xxx.png）
  const fileName = filePath.split(/[/\\]/).pop();
  // 2. 用 文件ID + 文件名 拼出正确的访问路径
  // 因为我们在后端挂载的路径是 /media/images，它对应的是 data/images 目录
  // 所以实际文件路径对应 /media/images/{fileId}/{fileName}
  return `/media/images/${fileId}/${fileName}`;
};

// 加载图片列表
const loadImages = async () => {
  try {
    const res = await fetchDocumentImages(fileId);
    imageList.value = res.data;
    if (imageList.value.length > 0) {
      selectImage(imageList.value[0]);
    }
  } catch {
    ElMessage.error("获取图片列表失败");
  }
};

// 选中图片
const selectImage = (img: ImageItem) => {
  currentImage.value = img;
  editCaption.value = img.caption || "";
};

// 保存修正
const handleSave = async () => {
  if (!currentImage.value) return;
  saving.value = true;
  try {
    await updateImageCaption(fileId, currentImage.value.image_id, editCaption.value);
    ElMessage.success("保存成功");
    // 更新本地状态
    currentImage.value.caption = editCaption.value;
    const index = imageList.value.findIndex((i) => i.image_id === currentImage.value?.image_id);
    if (index !== -1) {
      imageList.value[index].caption = editCaption.value;
    }
  } catch {
    ElMessage.error("保存失败");
  } finally {
    saving.value = false;
  }
};

// 返回上一页
const goBack = () => {
  router.push("/admin/documents");
};

onMounted(() => {
  if (!fileId) {
    ElMessage.error("缺少文件 ID");
    goBack();
    return;
  }
  loadImages();
});
</script>

<style scoped>
.app-container {
  height: 100%;
  display: flex;
  flex-direction: column;
}
.mt-4 {
  margin-top: 20px;
  flex: 1;
  min-height: 0;
  display: flex;
  align-items: stretch; /* 让左右两列高度拉齐 */
}
/* 让 el-row 内部的两列都撑满高度 */
.mt-4 > .el-col {
  height: 100%;
  display: flex;
  flex-direction: column;
}
.image-list-card {
  flex: 1;                /* 撑满所在列高度 */
  display: flex;
  flex-direction: column;
  height: 100%;           /* 移除原来的 calc(100vh - 160px) */
  min-height: 0;
  overflow: hidden;
}
.image-list-card :deep(.el-card__body) {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
}
.image-scroll-container {
  flex: 1;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding-right: 5px;
}
.detail-card {
  flex: 1;
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  overflow: hidden;
}
.detail-card :deep(.el-card__body) {
  flex: 1;
  overflow-y: auto;
  min-height: 0;
}
.image-thumb {
  padding: 8px;
  cursor: pointer;
  background-color: #fafafa;
  border: 2px solid transparent;
  border-radius: 6px;
  transition: all 0.2s;
}
.image-thumb:hover {
  background-color: #f0f2f5;
}
.image-thumb.active {
  background-color: var(--el-color-primary-light-9);
  border-color: var(--el-color-primary);
}
.thumb-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 8px;
  font-size: 13px;
  color: #606266;
}
.image-preview-large {
  display: flex;
  justify-content: center;
  padding: 10px;
  background-color: #f5f7fa;
  border-radius: 6px;
}
.context-box {
  max-height: 200px;
  padding: 12px;
  overflow-y: auto;
  font-size: 14px;
  line-height: 1.6;
  color: #666;
  white-space: pre-wrap;
  background-color: #f8f9fa;
  border-left: 4px solid var(--el-color-info);
  border-radius: 4px;
}
.submit-action {
  margin-top: 20px;
  text-align: right;
}
</style>
