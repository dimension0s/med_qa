<template>
  <div class="chat-container">
    <!-- 左侧侧边栏，通过 isCollapsed 控制宽度 -->
    <div class="sidebar" :class="{ 'is-collapsed': isCollapsed }">
      <div class="sidebar-content">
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
            {{ isMultiSelectMode ? '取消' : '多选' }}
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
              {{ chat.title || '新对话' }}
            </span>
            <div v-if="!isMultiSelectMode" class="item-actions" @click.stop>
              <el-dropdown trigger="click" @command="(cmd) => handleChatCommand(cmd, chat.id)">
                <el-icon class="more-icon"><MoreFilled /></el-icon>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item command="delete" style="color: #f56c6c;">删除对话</el-dropdown-item>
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
            <el-button type="danger" size="small" :disabled="selectedChats.length === 0" @click="handleBatchDelete">
              删除选中
            </el-button>
          </div>
        </div>
      </div>
    </div>

    <!-- 折叠按钮 -->
    <div class="collapse-btn" @click="toggleSidebar">
      <el-icon><Expand v-if="isCollapsed" /><Fold v-else /></el-icon>
    </div>

    <!-- 右侧主对话区 -->
    <div class="main-area">
      <div class="messages" ref="messagesRef">
        <div v-if="messages.length === 0" class="empty-state">
          <h2>有什么医疗问题我可以帮您？</h2>
          <p>您可以尝试询问：什么是药物的半衰期？高血压平时要注意什么？</p>
        </div>

        <!-- 消息渲染：移除了 avatar 头像区域 -->
        <div v-for="(msg, index) in messages" :key="index" :class="['message', msg.role]">
          <div class="content-wrapper">
            <div class="bubble">
              <div v-if="msg.isStreaming && !msg.content" class="loading-dots">
                正在思考<span>.</span><span>.</span><span>.</span>
              </div>
              <div v-else class="markdown-body" v-html="renderMarkdown(msg.content)"></div>
            </div>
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
  } catch (error) {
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
    } catch (e) {}
  }
};

const handleBatchDelete = async () => {
  if (selectedChats.value.length === 0) return;
  try {
    await ElMessageBox.confirm(`确定要删除选中的 ${selectedChats.value.length} 个对话吗？`, "批量删除", {
      confirmButtonText: "删除",
      cancelButtonText: "取消",
      type: "warning",
    });
    await doDelete(selectedChats.value);
  } catch (e) {}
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
  } catch (error) {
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
  display: flex;
  height: 100%; /* 改为 100%，自动适应 Layout 剩余高度 */
  width: 100%;
  overflow: hidden;
  background-color: #f7f7f8;
  position: relative;
}

/* 左侧侧边栏 */
.sidebar {
  width: 260px;
  background-color: #ffffff;
  border-right: 1px solid #e5e7eb;
  transition: width 0.3s ease, padding 0.3s ease;
  overflow: hidden;
  flex-shrink: 0;
}
.sidebar.is-collapsed {
  width: 0;
  border-right: none;
}

.sidebar-content {
  width: 260px;
  height: 100%;
  display: flex;
  flex-direction: column;
  padding: 16px;
  box-sizing: border-box;
}

/* 折叠按钮 */
.collapse-btn {
  position: absolute;
  top: 16px;
  left: 245px;
  width: 30px;
  height: 30px;
  background: rgba(255, 255, 255, 0.9);
  backdrop-filter: blur(4px);
  border: 1px solid #e5e7eb;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  z-index: 100;
  box-shadow: 0 2px 6px rgba(0,0,0,0.08);
  color: #6b7280;
  transition: all 0.3s ease;
}
.collapse-btn:hover {
  color: var(--el-color-primary);
  box-shadow: 0 2px 10px rgba(0,0,0,0.15);
  transform: scale(1.05);
}
.sidebar.is-collapsed ~ .collapse-btn {
  left: 10px;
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
  overflow-y: auto;
  margin-bottom: 16px;
}
.history-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 10px;
  border-radius: 6px;
  cursor: pointer;
  font-size: 14px;
  color: #4b5563;
  margin-bottom: 4px;
}
.history-item:hover {
  background-color: #f9fafb;
}
.history-item.active {
  background-color: #f3f4f6;
  font-weight: 500;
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
.item-actions {
  opacity: 0;
  transition: opacity 0.2s;
  margin-left: 4px;
}
.history-item:hover .item-actions {
  opacity: 1;
}
.more-icon {
  cursor: pointer;
  color: #9ca3af;
  padding: 4px;
  transform: rotate(90deg);
}
.more-icon:hover {
  color: #4b5563;
}

/* 底部区域 */
.sidebar-footer {
  border-top: 1px solid #e5e7eb;
  padding-top: 16px;
  min-height: 48px;
}
.user-info {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 14px;
}
.batch-action-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.selected-count {
  font-size: 13px;
  color: #6b7280;
}

/* 右侧主区域 */
.main-area {
  flex: 1;
  display: flex;
  flex-direction: column;
  position: relative;
  height: 100%;      /* 新增 */
  overflow: hidden;  /* 新增：防止内部把整体撑开 */
}
.messages {
  flex: 1;
  overflow-y: auto;
  padding: 40px 10%;
  scroll-behavior: smooth;
  min-height: 0;     /* 关键：允许 flex 子项在溢出时收缩，从而触发内部滚动 */
}
.empty-state {
  text-align: center;
  margin-top: 20vh;
  color: #6b7280;
}

/* ================= 消息气泡重构 ================= */
.message {
  display: flex;
  margin-bottom: 24px;
  width: 100%;
}
.message.user {
  justify-content: flex-end; /* 用户消息靠右 */
}
.content-wrapper {
  max-width: 80%;
  display: flex;
  flex-direction: column;
  max-width: 80%;
}
.message.user .content-wrapper {
  align-items: flex-end;
}
.message.assistant {
  justify-content: flex-start; /* AI消息靠左 */
}

/* 通用气泡基础样式 */
.bubble {
  word-wrap: break-word;
}

/* 用户气泡：胶囊形状，完美贴合文字 */
.message.user .bubble {
  background-color: #1E90FF;
  background-color: rgba(210, 227, 241, 0.8);
  color: #1f2937;
  font-size: 15px;
  line-height: 1.5;
  padding: 6px 16px;
  border-radius: 9999px; /* 关键：胶囊形状 */
  display: inline-block;
  width: fit-content;
  max-width: 100%;
  text-align: left;
  white-space: nowrap;   /* 单行时不换行，保证是标准胶囊 */
  word-wrap: break-word;
}

/* 修复 Markdown 渲染导致的底部/顶部多余空隙 */
.message.user .bubble .markdown-body {
  display: inline; /* 让内容以行内方式贴合，不影响高度 */
}
.message.user .bubble .markdown-body p {
  margin: 0; /* 关键：去掉 p 标签默认的上下 margin */
  line-height: 1.5;
}
.message.user .bubble .markdown-body p:empty {
  display: none;
}

/* AI 气泡：无背景，无边框，融于灰色背景 */
.message.assistant .bubble {
  background-color: transparent;
  border: none;
  box-shadow: none;
  padding: 0;
  color: #1f2937;
  font-size: 15px;
  line-height: 1.7;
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
  0% { opacity: 0.2; }
  20% { opacity: 1; }
  100% { opacity: 0.2; }
}
/* ================= 调整回答框 Markdown 紧凑排版 ================= */
:deep(.markdown-body) {
  line-height: 1.6;
}
/* 隐藏 Markdown 渲染产生的空段落和多余换行 */
:deep(.markdown-body p:empty) {
  display: none !important;
}

:deep(.markdown-body br) {
  display: none !important;
}

/* 段落间距收紧，去掉多余的上下空行 */
:deep(.markdown-body p) {
  margin: 0 0 0.4em 0 !important;
  margin-top: 0 !important;
  margin-bottom: 4px !important;
}
:deep(.markdown-body p:last-child) {
  margin-bottom: 0 !important;
}

/* 标题间距收紧 */
:deep(.markdown-body h1),
:deep(.markdown-body h2),
:deep(.markdown-body h3),
:deep(.markdown-body h4) {
  margin-top: 8px !important;
  margin-bottom: 2px !important;
}

/* 列表间距收紧 */
:deep(.markdown-body ul),
:deep(.markdown-body ol) {
  margin-top: 0 !important;
  margin-bottom: 6px !important;
  padding-left: 20px;
}

:deep(.markdown-body li) {
  margin-bottom: 3px !important;
}

:deep(.markdown-body li > p) {
  margin-bottom: 2px !important;
}

/* 最后一个元素不要底部多余间距 */
:deep(.markdown-body > *:last-child) {
  margin-bottom: 0 !important;
}

/* 底部输入区 */
.input-area {
  padding: 20px 10%;
  background: linear-gradient(180deg, rgba(247,247,248,0) 0%, #f7f7f8 20%);
  flex-shrink: 0;    /* 关键：防止输入框被 flex 压缩 */
}
.input-wrapper {
  position: relative;
  display: flex;
  align-items: flex-end;
  background: white;
  border-radius: 24px; /* 让输入框也稍微圆润一些，与气泡风格呼应 */
  padding: 8px 12px;
  box-shadow: 0 4px 6px -1px rgba(0,0,0,0.05);
  border: 1px solid #e5e7eb;
}
/* 去掉输入框内部自带的边框和聚焦蓝框，统一由外层 .input-wrapper 控制 */
:deep(.el-textarea__inner) {
  box-shadow: none !important;
  border: none !important;
  outline: none !important;
  background: transparent !important;
  padding: 8px 12px;
  resize: none;
}
/* 强制去掉聚焦时的状态框 */
:deep(.el-textarea__inner:focus) {
  box-shadow: none !important;
  border: none !important;
  outline: none !important;
}


.send-btn {
  margin-left: 8px;
  margin-bottom: 2px;
  border-radius: 18px;conda
}
</style>
