// src/api/chat.ts
import axios from "axios";

// 专门获取历史记录
export function fetchChatHistory(sessionId: string) {
  return axios.get(`/chat/history/${sessionId}`);
}

export interface ChatMessage {
  id?: string;          // 消息唯一标识
  role: "user" | "assistant";
  content: string;
  citations?: any[];
  isStreaming?: boolean;
}

export interface ChatStreamOptions {
  question: string;
  sessionId: string;
  onMeta: (meta: any) => void;
  onToken: (text: string) => void;
  onDone: () => void;
  onError: (err: any) => void;
}

// 处理流式响应
export async function fetchChatStream(options: ChatStreamOptions) {
  try {
    const response = await fetch("/chat/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question: options.question,
        session_id: options.sessionId,
        top_k: 5,
      }),
    });

    if (!response.ok) {
      throw new Error(`HTTP error! status: ${response.status}`);
    }

    const reader = response.body?.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";

    while (true) {
      const { done, value } = await reader!.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const parts = buffer.split("\n\n");
      buffer = parts.pop() || ""; // 最后一部分可能不完整，留到下次

      for (const part of parts) {
        if (!part.trim()) continue;
        const lines = part.split("\n");
        const eventLine = lines.find((l) => l.startsWith("event:"));
        const dataLine = lines.find((l) => l.startsWith("data:"));

        if (!eventLine || !dataLine) continue;

        const event = eventLine.replace("event:", "").trim();
        const dataStr = dataLine.replace("data:", "").trim();
        const data = JSON.parse(dataStr);

        if (event === "meta") {
          options.onMeta(data);
        } else if (event === "token") {
          options.onToken(data.text);
        } else if (event === "done") {
          options.onDone();
        } else if (event === "error") {
          options.onError(data.message);
        }
      }
    }
  } catch (error) {
    options.onError(error);
  }
}

// 删除指定的会话
export function deleteChatSession(sessionId: string) {
  return axios.delete(`/chat/history/${sessionId}`);
}
