import axios from "axios";

// 创建专门针对 admin 接口的实例（走 Vite 代理）
const adminApi = axios.create({
  baseURL: "/admin",
  timeout: 30000,
});

export interface DocumentItem {
  file_id: string;
  file_name: string;
  parse_status: string;
  page_count: number;
  upload_time: string;
  error_message?: string;
}

export interface DocumentListResponse {
  total: number;
  items: DocumentItem[];
}

// 获取文件列表
export function fetchDocuments(params?: { page?: number; size?: number }) {
  return adminApi.get<DocumentListResponse>("/documents", { params });
}

// 上传文件（如果需要额外的配置可以在这里改）
export function getUploadUrl() {
  return "/admin/documents/upload";
}

export interface ImageItem {
  image_id: string;
  page_no: number;
  file_path: string;
  caption: string | null;
  context_text: string | null;
}

// 获取某文档的图片列表
export function fetchDocumentImages(fileId: string) {
  return adminApi.get<ImageItem[]>(`/documents/${fileId}/images`);
}

// 更新图片的 caption
export function updateImageCaption(fileId: string, imageId: string, caption: string) {
  return adminApi.patch(`/documents/${fileId}/images/${imageId}`, { caption });
}

export interface ChunkConfig {
  chunk_size: number;
  chunk_overlap: number;
}

// 获取当前 chunk 配置
export function fetchChunkConfig() {
  return adminApi.get<ChunkConfig>("/config/chunk");
}

// 更新 chunk 配置
export function updateChunkConfig(data: ChunkConfig) {
  return adminApi.put<ChunkConfig>("/config/chunk", data);
}
