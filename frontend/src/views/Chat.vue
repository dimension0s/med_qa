<template>
  <div class="chat-container">
    <!-- 左侧侧边栏，通过 isCollapsed 控制宽度 -->
    <div class="sidebar" :class="{ 'is-collapsed': isCollapsed }">
      <!-- 侧边栏内容 (折叠时隐藏) -->
      <div class="sidebar-content">
        <div class="logo">Med QA</div>

        <div class="sidebar-actions">
          <el-button type="primary" class="new-chat-btn" plain @click="newChat">
            + 新建对话
          </el-button>
          <el-button
            :type="isMultiSelectMode ? 'default' : 'primary'"
            plain
            class="multi-btn"
            @click="toggleMultiSelect"
          >
            {{ isMultiSelectMode ? "取消" : "多选" }}
          </el-button>
        </div>

        <div class="history-list">
          <div
            v-for="chat in historyList"
            :key="chat.id"
            :class="['history-item', { active: sessionId === chat.id && !isMultiSelectMode }]"
            @click="handleItemClick(chat.id)"
          >
            <el-checkbox
              v-if="isMultiSelectMode"
              :model-value="selectedChats.includes(chat.id)"
              class="item-checkbox"
              @click.stop="toggleSelect(chat.id)"
            />
            <span class="item-title" :class="{ 'is-multi': isMultiSelectMode }">
              {{ chat.title || "新对话" }}
            </span>
            <div v-if="!isMultiSelectMode" class="item-actions" @click.stop>
              <el-dropdown trigger="click" @command="(cmd) => handleChatCommand(cmd, chat.id)">
                <el-icon class="more-icon"><MoreFilled /></el-icon>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item command="delete" style="color: #f56c6c">
                      删除对话
                    </el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
            </div>
          </div>
        </div>

        <div class="sidebar-footer">
          <div v-if="!isMultiSelectMode" class="user-info">
            <el-avatar size="small">U</el-avatar>
            <span>普通用户</span>
          </div>
          <div v-else class="batch-action-bar">
            <span class="selected-count">已选 {{ selectedChats.length }} 项</span>
            <el-button
              type="danger"
              size="small"
              :disabled="selectedChats.length === 0"
              @click="handleBatchDelete"
            >
              删除选中
            </el-button>
          </div>
        </div>
      </div>
    </div>

    <!-- 折叠按钮，放在最外层，绝对定位固定在边缘 -->
    <div class="collapse-btn" @click="toggleSidebar">
      <el-icon>
        <Expand v-if="isCollapsed" />
        <Fold v-else />
      </el-icon>
    </div>

    <!-- 右侧主对话区 -->
    <div class="main-area">
      <div ref="messagesRef" class="messages">
        <div v-if="messages.length === 0" class="empty-state">
          <h2>有什么医疗问题我可以帮您？</h2>
          <p>您可以尝试询问：什么是药物的半衰期？高血压平时要注意什么？</p>
        </div>

        <div v-for="(msg, index) in messages" :key="index" :class="['message', msg.role]">
          <div class="avatar">
            <el-avatar :icon="msg.role === 'user' ? 'User' : 'Service'" :size="36" />
          </div>
          <div class="content-wrapper">
            <div class="bubble">
              <div v-if="msg.isStreaming && !msg.content" class="loading-dots">
                正在思考
                <span>.</span>
                <span>.</span>
                <span>.</span>
              </div>
              <div v-else class="markdown-body" v-html="renderMarkdown(msg.content)"></div>
            </div>
            <!-- 删掉或注释掉下面这段代码 -->
            <!--
            <div
              v-if="msg.role === 'assistant' && msg.citations && msg.citations.length > 0"
              class="citations"
            >
              <div class="citation-title">📚 参考资料 ({{ msg.citations.length }})</div>
              <div class="citation-list">
                <div v-for="(cite, cIndex) in msg.citations" :key="cIndex" class="citation-item">
                  <div class="cite-header">
                    <span class="cite-index">[资料 {{ cIndex + 1 }}]</span>
                    <span class="cite-page">第 {{ cite.page_no }} 页</span>
                  </div>
                  <div class="cite-preview">{{ cite.preview }}</div>
                </div>
              </div>
            </div>
             -->
          </div>
        </div>
      </div>

      <div class="input-area">
        <div class="input-wrapper">
          <el-input
            v-model="inputText"
            type="textarea"
            :autosize="{ minRows: 1, maxRows: 4 }"
            placeholder="输入您的医疗问题... (Shift + Enter 换行)"
            @keydown.enter.prevent="handleEnter"
          />
          <el-button
            type="primary"
            :loading="isLoading"
            :disabled="!inputText.trim()"
            class="send-btn"
            @click="sendMessage"
          >
            发送
          </el-button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, nextTick, onMounted } from "vue";
import { marked } from "marked";
import DOMPurify from "dompurify";
import { ElMessage, ElMessageBox } from "element-plus";
import { MoreFilled, Expand, Fold } from "@element-plus/icons-vue";
import { fetchChatStream, fetchChatHistory, deleteChatSession, type ChatMessage } from "@/api/chat";

const messages = ref<ChatMessage[]>([]);
const inputText = ref("");
const isLoading = ref(false);
const sessionId = ref("");
const messagesRef = ref<HTMLElement | null>(null);
const historyList = ref<{ id: string; title: string }[]>([]);

const isCollapsed = ref(false);
const toggleSidebar = () => {
  isCollapsed.value = !isCollapsed.value;
};

const isMultiSelectMode = ref(false);
const selectedChats = ref<string[]>([]);

onMounted(() => {
  const saved = localStorage.getItem("chat_history_list");
  if (saved) {
    historyList.value = JSON.parse(saved);
    if (historyList.value.length > 0) {
      switchChat(historyList.value[0].id);
      return;
    }
  }
  initNewChatState();
});

const saveHistoryList = () => {
  localStorage.setItem("chat_history_list", JSON.stringify(historyList.value));
};

const initNewChatState = () => {
  sessionId.value = crypto.randomUUID();
  messages.value = [];
  inputText.value = "";
};

const newChat = () => {
  isMultiSelectMode.value = false;
  selectedChats.value = [];
  initNewChatState();
};

const handleItemClick = (id: string) => {
  if (isMultiSelectMode.value) {
    toggleSelect(id);
  } else {
    switchChat(id);
  }
};

const switchChat = async (id: string) => {
  if (sessionId.value === id) return;
  sessionId.value = id;
  messages.value = [];
  isLoading.value = true;

  try {
    const res = await fetchChatHistory(id);
    messages.value = res.data.map((m: any) => ({
      role: m.role,
      content: m.content,
      citations: [],
    }));
    scrollToBottom();
  } catch {
    ElMessage.error("加载历史记录失败");
  } finally {
    isLoading.value = false;
  }
};

const toggleMultiSelect = () => {
  isMultiSelectMode.value = !isMultiSelectMode.value;
  selectedChats.value = [];
};

const toggleSelect = (id: string) => {
  const index = selectedChats.value.indexOf(id);
  if (index > -1) {
    selectedChats.value.splice(index, 1);
  } else {
    selectedChats.value.push(id);
  }
};

const handleChatCommand = async (command: string, chatId: string) => {
  if (command === "delete") {
    try {
      await ElMessageBox.confirm("确定要删除该对话记录吗？删除后不可恢复。", "提示", {
        confirmButtonText: "删除",
        cancelButtonText: "取消",
        type: "warning",
      });
      await doDelete([chatId]);
    } catch {}
  }
};

const handleBatchDelete = async () => {
  if (selectedChats.value.length === 0) return;
  try {
    await ElMessageBox.confirm(
      `确定要删除选中的 ${selectedChats.value.length} 个对话吗？`,
      "批量删除",
      {
        confirmButtonText: "删除",
        cancelButtonText: "取消",
        type: "warning",
      },
    );
    await doDelete(selectedChats.value);
  } catch {}
};

const doDelete = async (ids: string[]) => {
  try {
    for (const id of ids) {
      await deleteChatSession(id);
    }
    historyList.value = historyList.value.filter((c) => !ids.includes(c.id));
    saveHistoryList();

    if (ids.includes(sessionId.value)) {
      initNewChatState();
    }

    isMultiSelectMode.value = false;
    selectedChats.value = [];
    ElMessage.success("删除成功");
  } catch {
    ElMessage.error("删除失败");
  }
};

const renderMarkdown = (text: string) => {
  if (!text) return "";
  const html = marked.parse(text) as string;
  return DOMPurify.sanitize(html);
};

const scrollToBottom = async () => {
  await nextTick();
  if (messagesRef.value) {
    messagesRef.value.scrollTop = messagesRef.value.scrollHeight;
  }
};

const handleEnter = (e: KeyboardEvent) => {
  if (e.shiftKey) return;
  sendMessage();
};

const sendMessage = async () => {
  const text = inputText.value.trim();
  if (!text || isLoading.value) return;

  const currentChat = historyList.value.find((c) => c.id === sessionId.value);

  if (!currentChat) {
    const title = text.slice(0, 12) + (text.length > 12 ? "..." : "");
    historyList.value.unshift({ id: sessionId.value, title });
    saveHistoryList();
  }

  messages.value.push({ role: "user", content: text });
  inputText.value = "";
  scrollToBottom();

  const aiMsgIndex = messages.value.length;
  messages.value.push({
    role: "assistant",
    content: "",
    citations: [],
    isStreaming: true,
  });
  isLoading.value = true;

  await fetchChatStream({
    question: text,
    sessionId: sessionId.value,
    onMeta: (meta) => {
      messages.value[aiMsgIndex].citations = meta.citations || [];
      scrollToBottom();
    },
    onToken: (token) => {
      messages.value[aiMsgIndex].content += token;
      scrollToBottom();
    },
    onDone: () => {
      messages.value[aiMsgIndex].isStreaming = false;
      isLoading.value = false;
      scrollToBottom();
    },
    onError: (err) => {
      ElMessage.error("对话请求失败");
      messages.value[aiMsgIndex].content += "\n\n[请求发生错误，请重试]";
      messages.value[aiMsgIndex].isStreaming = false;
      isLoading.value = false;
      console.error(err);
    },
  });
};
</script>

<style scoped>
.chat-container {
  position: relative;
  display: flex;
  width: 100%;
  height: 100%;
  overflow: hidden;
  background-color: #f7f7f8;
}

/* 左侧侧边栏 */
.sidebar {
  flex-shrink: 0;
  width: 260px;
  overflow: hidden;
  background-color: #ffffff;
  border-right: 1px solid #e5e7eb;
  transition:
    width 0.3s ease,
    padding 0.3s ease;
}
.sidebar.is-collapsed {
  width: 0;
  border-right: none;
}

/* 侧边栏内部包裹器，防止文字在折叠时换行 */
.sidebar-content {
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  width: 260px;
  height: 100%;
  padding: 16px;
}

/* 折叠按钮，固定在左侧边缘 */
.collapse-btn {
  position: absolute;
  top: 16px;
  left: 245px; /* 260 - 15 */
  z-index: 100;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  color: #6b7280;
  cursor: pointer;
  background: rgba(255, 255, 255, 0.9);
  border: 1px solid #e5e7eb;
  border-radius: 50%;
  box-shadow: 0 2px 6px rgba(0, 0, 0, 0.08);
  backdrop-filter: blur(4px);
  transition: all 0.3s ease;
}
.collapse-btn:hover {
  color: var(--el-color-primary);
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.15);
  transform: scale(1.05);
}
/* 当侧边栏收起时，按钮贴合左侧 */
.sidebar.is-collapsed ~ .collapse-btn {
  left: 10px;
}

.logo {
  margin-bottom: 20px;
  font-size: 20px;
  font-weight: bold;
  color: var(--el-color-primary);
  text-align: center;
}

/* 顶部操作行 */
.sidebar-actions {
  display: flex;
  gap: 8px;
  margin-bottom: 20px;
}
.new-chat-btn {
  flex: 1;
  margin-bottom: 0 !important;
}
.multi-btn {
  width: 60px;
  padding: 8px 0;
}

/* 历史列表 */
.history-list {
  flex: 1;
  margin-bottom: 16px;
  overflow-y: auto;
}
.history-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 10px;
  margin-bottom: 4px;
  font-size: 14px;
  color: #4b5563;
  cursor: pointer;
  border-radius: 6px;
}
.history-item:hover {
  background-color: #f9fafb;
}
.history-item.active {
  font-weight: 500;
  background-color: #f3f4f6;
}

.item-title {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.item-title.is-multi {
  margin-left: 8px;
}
.item-checkbox {
  margin-right: 0;
}

/* 悬浮显示的更多按钮 */
.item-actions {
  margin-left: 4px;
  opacity: 0;
  transition: opacity 0.2s;
}
.history-item:hover .item-actions {
  opacity: 1;
}
.more-icon {
  padding: 4px;
  color: #9ca3af;
  cursor: pointer;
  transform: rotate(90deg);
}
.more-icon:hover {
  color: #4b5563;
}

/* 底部区域（用户信息/批量操作） */
.sidebar-footer {
  min-height: 48px;
  padding-top: 16px;
  border-top: 1px solid #e5e7eb;
}
.user-info {
  display: flex;
  gap: 10px;
  align-items: center;
  font-size: 14px;
}

/* 批量操作栏 */
.batch-action-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.selected-count {
  font-size: 13px;
  color: #6b7280;
}

/* 右侧主区域 */
.main-area {
  position: relative;
  display: flex;
  flex: 1;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
}
.messages {
  flex: 1;
  padding: 40px 10%;
  overflow-y: auto;
  scroll-behavior: smooth;
  /* 留出底部输入框的空间，防止最后一条消息被遮挡 */
  padding-bottom: 20px;
}
.empty-state {
  margin-top: 20vh;
  color: #6b7280;
  text-align: center;
}
.message {
  display: flex;
  gap: 16px;
  margin-bottom: 30px;
}
.message.user {
  flex-direction: row-reverse;
}
.content-wrapper {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-width: 80%;
}
.message.user .content-wrapper {
  align-items: flex-end;
}
.bubble {
  padding: 12px 16px;
  font-size: 15px;
  line-height: 1.6;
  overflow-wrap: break-word;
  border-radius: 12px;
}
.message.user .bubble {
  color: white;
  background-color: var(--el-color-primary);
  border-top-right-radius: 2px;
}
.message.assistant .bubble {
  color: #1f2937;
  background-color: white;
  border: 1px solid #e5e7eb;
  border-top-left-radius: 2px;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.05);
}

/* 打字机与 Markdown */
.loading-dots span {
  animation: blink 1.4s infinite both;
}
.loading-dots span:nth-child(2) {
  animation-delay: 0.2s;
}
.loading-dots span:nth-child(3) {
  animation-delay: 0.4s;
}
@keyframes blink {
  0% {
    opacity: 0.2;
  }
  20% {
    opacity: 1;
  }
  100% {
    opacity: 0.2;
  }
}
:deep(.markdown-body p) {
  margin-bottom: 10px;
}
:deep(.markdown-body p:last-child) {
  margin-bottom: 0;
}
:deep(.markdown-body strong) {
  color: #111827;
}
:deep(.markdown-body ul),
:deep(.markdown-body ol) {
  padding-left: 20px;
  margin-bottom: 10px;
}

/* 引用卡片 */
.citations {
  padding: 12px;
  margin-top: 8px;
  font-size: 13px;
  background-color: #f9fafb;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
}
.citation-title {
  margin-bottom: 8px;
  font-weight: 600;
  color: #4b5563;
}
.citation-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.citation-item {
  padding: 8px 12px;
  background: white;
  border: 1px solid #f3f4f6;
  border-radius: 6px;
}
.cite-header {
  display: flex;
  justify-content: space-between;
  margin-bottom: 4px;
}
.cite-index {
  font-weight: bold;
  color: var(--el-color-primary);
}
.cite-page {
  color: #9ca3af;
}
.cite-preview {
  line-height: 1.4;
  color: #6b7280;
}

/* 底部输入区 */
.input-area {
  padding: 20px 10%;
  background: linear-gradient(180deg, rgba(247, 247, 248, 0) 0%, #f7f7f8 20%);
  /* 确保输入框不会被 flex 压缩 */
  flex-shrink: 0;
}
.input-wrapper {
  position: relative;
  display: flex;
  align-items: flex-end;
  padding: 8px;
  background: white;
  border: 1px solid #e5e7eb;
  border-radius: 12px;
  box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.05);
}
:deep(.el-textarea__inner) {
  padding: 8px 12px;
  background: transparent;
  box-shadow: none !important;
}
.send-btn {
  margin-bottom: 2px;
  margin-left: 8px;
}
</style>
