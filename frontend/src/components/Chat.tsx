import React, { useEffect, useRef, useState } from 'react';
import { createSession, deleteSession, getMessages, getSessions, streamChat } from '../api';
import type { ChatSession, StreamEvent, UserLocation } from '../api/types';

interface AttachedImage {
  id: number;
  name: string;
  url: string;
}

interface Message {
  id: number;
  text: string;
  sender: 'user' | 'bot';
  status?: string;
  tools?: ToolEvent[];
  images?: AttachedImage[];
}

interface ToolEvent {
  id: number;
  name: string;
  status: 'running' | 'done';
  content?: string;
}

interface ChatProps {
  token: string;
  onLogout: () => void;
  onOpenImageAgent: () => void;
}

const MAX_IMAGE_COUNT = 4;
const MAX_IMAGE_SIZE = 5 * 1024 * 1024;

const welcomeMessage: Message = {
  id: 1,
  text: '你好，我是 AI 助手。可以发文字，也可以上传图片让我分析。',
  sender: 'bot',
};

const cleanStreamChunk = (chunk: string) => chunk.replace(/\u0000/g, '').replace(/\r/g, '');

const escapeHtml = (value: string) =>
  value.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

const renderInlineMarkdown = (text: string) => {
  const escaped = escapeHtml(text);
  return escaped
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/\*([^*]+)\*/g, '<em>$1</em>');
};

const readImageFile = (file: File) =>
  new Promise<AttachedImage>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () =>
      resolve({
        id: Date.now() + Math.random(),
        name: file.name,
        url: String(reader.result),
      });
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });

const ChartBlock: React.FC<{ code: string }> = ({ code }) => {
  try {
    const chart = JSON.parse(code) as { title?: string; labels?: string[]; values?: number[] };
    const labels = chart.labels ?? [];
    const values = chart.values ?? [];
    const max = Math.max(...values, 1);
    const width = 360;
    const height = 220;
    const barWidth = labels.length ? Math.max(18, (width - 60) / labels.length - 10) : 24;

    return (
      <div className="chart-block">
        {chart.title && <div className="chart-title">{chart.title}</div>}
        <svg viewBox={`0 0 ${width} ${height}`} role="img">
          {values.map((value, index) => {
            const barHeight = (value / max) * 130;
            const x = 42 + index * (barWidth + 10);
            const y = 165 - barHeight;
            return (
              <g key={`${labels[index]}-${index}`}>
                <rect x={x} y={y} width={barWidth} height={barHeight} rx="3" />
                <text x={x + barWidth / 2} y={185} textAnchor="middle">
                  {labels[index]}
                </text>
                <text x={x + barWidth / 2} y={y - 6} textAnchor="middle">
                  {value}
                </text>
              </g>
            );
          })}
        </svg>
      </div>
    );
  } catch {
    return (
      <pre className="code-block">
        <code>{code}</code>
      </pre>
    );
  }
};

const MarkdownContent: React.FC<{ text: string }> = ({ text }) => {
  const nodes: React.ReactNode[] = [];
  const pattern = /```([\w-]*)\n([\s\S]*?)```/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null;

  while ((match = pattern.exec(text))) {
    const before = text.slice(lastIndex, match.index);
    if (before.trim()) {
      before
        .split('\n')
        .filter((line) => line.trim())
        .forEach((line, index) => {
          nodes.push(
            <p
              key={`text-${lastIndex}-${index}`}
              dangerouslySetInnerHTML={{ __html: renderInlineMarkdown(line) }}
            />,
          );
        });
    }

    const language = (match[1] || '').toLowerCase();
    const code = match[2].trim();
    nodes.push(
      language === 'chart' ? (
        <ChartBlock key={`chart-${match.index}`} code={code} />
      ) : (
        <pre className="code-block" key={`code-${match.index}`}>
          <code>{code}</code>
        </pre>
      ),
    );
    lastIndex = pattern.lastIndex;
  }

  const tail = text.slice(lastIndex);
  if (tail.trim()) {
    tail
      .split('\n')
      .filter((line) => line.trim())
      .forEach((line, index) => {
        nodes.push(
          <p
            key={`tail-${index}`}
            dangerouslySetInnerHTML={{ __html: renderInlineMarkdown(line) }}
          />,
        );
      });
  }

  return <>{nodes.length ? nodes : <p>{text}</p>}</>;
};

const Chat: React.FC<ChatProps> = ({ token, onLogout, onOpenImageAgent }) => {
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<number | null>(null);
  const [messages, setMessages] = useState<Message[]>([welcomeMessage]);
  const [inputValue, setInputValue] = useState('');
  const [selectedImages, setSelectedImages] = useState<AttachedImage[]>([]);
  const [imageError, setImageError] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [userLocation, setUserLocation] = useState<UserLocation>();
  const [locationStatus, setLocationStatus] = useState('定位未授权');
  const abortControllerRef = useRef<AbortController | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);

  const loadSessions = async (preferredSessionId?: number) => {
    const data = await getSessions(token);
    setSessions(data.sessions);
    setActiveSessionId(preferredSessionId ?? data.sessions[0]?.id ?? null);
  };

  useEffect(() => {
    loadSessions().catch(() => {
      setSessions([]);
      setActiveSessionId(null);
    });
  }, [token]);

  useEffect(() => {
    navigator.geolocation?.getCurrentPosition(
      (position) => {
        setUserLocation({
          latitude: position.coords.latitude,
          longitude: position.coords.longitude,
          accuracy: position.coords.accuracy,
        });
        setLocationStatus('定位已授权');
      },
      () => setLocationStatus('定位未授权'),
      { enableHighAccuracy: true, maximumAge: 60000, timeout: 8000 },
    );
  }, []);

  useEffect(() => {
    if (!activeSessionId) {
      setMessages([welcomeMessage]);
      return;
    }

    let ignore = false;
    getMessages(token, activeSessionId)
      .then((data) => {
        if (ignore) return;
        setMessages(
          data.messages.length
            ? data.messages.map((message) => ({
                id: message.id,
                text: message.content,
                sender: message.role === 'user' ? 'user' : 'bot',
              }))
            : [welcomeMessage],
        );
      })
      .catch(() => setMessages([welcomeMessage]));

    return () => {
      ignore = true;
    };
  }, [activeSessionId, token]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  const startNewSession = async () => {
    if (isLoading) return;
    const data = await createSession(token);
    setSessions((prev) => [data.session, ...prev]);
    setActiveSessionId(data.session.id);
    setMessages([welcomeMessage]);
    setSelectedImages([]);
    setImageError('');
  };

  const removeSession = async (sessionId: number) => {
    if (isLoading) return;
    await deleteSession(token, sessionId);
    const remaining = sessions.filter((session) => session.id !== sessionId);
    setSessions(remaining);
    if (activeSessionId === sessionId) {
      setActiveSessionId(remaining[0]?.id ?? null);
    }
  };

  const appendAssistantText = (messageId: number, chunk: string) => {
    const cleanChunk = cleanStreamChunk(chunk);
    if (!cleanChunk) return;

    setMessages((prev) => {
      const index = prev.findIndex((message) => message.id === messageId);
      if (index === -1) return prev;

      const next = [...prev];
      next[index] = { ...next[index], text: next[index].text + cleanChunk };
      return next;
    });
  };

  const applyStreamEvent = (messageId: number, event: StreamEvent) => {
    if (event.type === 'text') {
      appendAssistantText(messageId, event.content ?? '');
      return;
    }

    setMessages((prev) =>
      prev.map((message) => {
        if (message.id !== messageId) return message;

        if (event.type === 'status') {
          return { ...message, status: event.content };
        }
        if (event.type === 'tool_start') {
          return {
            ...message,
            status: event.content ?? '正在调用工具',
            tools: [
              ...(message.tools ?? []),
              {
                id: Date.now(),
                name: event.name ?? 'tool',
                status: 'running',
                content: event.content,
              },
            ],
          };
        }
        if (event.type === 'tool_end') {
          const tools = [...(message.tools ?? [])];
          const targetIndex = [...tools].reverse().findIndex((tool) => tool.name === (event.name ?? 'tool'));
          const index = targetIndex === -1 ? tools.length - 1 : tools.length - 1 - targetIndex;
          if (tools[index]) {
            tools[index] = { ...tools[index], status: 'done', content: event.content };
          }
          return { ...message, status: '工具调用完成', tools };
        }
        if (event.type === 'error') {
          return { ...message, status: event.content ?? '执行失败' };
        }
        if (event.type === 'done') {
          return { ...message, status: undefined };
        }
        return message;
      }),
    );
  };

  const handleImageChange = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(event.target.files ?? []);
    event.target.value = '';
    if (!files.length || isLoading) return;

    setImageError('');
    const room = MAX_IMAGE_COUNT - selectedImages.length;
    const nextFiles = files.slice(0, room);
    const rejected = files.length - nextFiles.length;
    const validFiles = nextFiles.filter((file) => file.type.startsWith('image/') && file.size <= MAX_IMAGE_SIZE);

    if (rejected || validFiles.length !== nextFiles.length) {
      setImageError(`最多上传 ${MAX_IMAGE_COUNT} 张图片，单张不超过 5MB。`);
    }

    if (!validFiles.length) return;

    try {
      const images = await Promise.all(validFiles.map(readImageFile));
      setSelectedImages((prev) => [...prev, ...images]);
    } catch {
      setImageError('图片读取失败，请重新选择。');
    }
  };

  const removeImage = (id: number) => {
    setSelectedImages((prev) => prev.filter((image) => image.id !== id));
    setImageError('');
  };

  const sendMessage = async () => {
    const prompt = inputValue.trim();
    if ((!prompt && !selectedImages.length) || isLoading) return;

    let sessionId = activeSessionId;
    if (!sessionId) {
      const data = await createSession(token);
      sessionId = data.session.id;
      setSessions((prev) => [data.session, ...prev]);
      setActiveSessionId(sessionId);
    }

    const imagesToSend = selectedImages;
    const visibleText = prompt || '请分析这张图片。';
    const userMessage: Message = {
      id: Date.now(),
      text: visibleText,
      sender: 'user',
      images: imagesToSend,
    };
    const assistantMessage: Message = { id: Date.now() + 1, text: '', sender: 'bot' };
    const controller = new AbortController();

    abortControllerRef.current = controller;
    setMessages((prev) => [
      ...prev.filter((message) => message.id !== welcomeMessage.id),
      userMessage,
      assistantMessage,
    ]);
    setInputValue('');
    setSelectedImages([]);
    setImageError('');
    setIsLoading(true);

    try {
      await streamChat(
        {
          prompt: visibleText,
          session_id: sessionId,
          location: userLocation,
          images: imagesToSend.map((image) => image.url),
        },
        token,
        (event) => applyStreamEvent(assistantMessage.id, event),
        controller.signal,
      );
      await loadSessions(sessionId);
    } catch {
      const fallbackText = controller.signal.aborted
        ? '已中断。'
        : '抱歉，我暂时无法响应。请稍后再试。';
      setMessages((prev) =>
        prev.map((message) =>
          message.id === assistantMessage.id && !message.text
            ? { ...message, text: fallbackText }
            : message,
        ),
      );
    } finally {
      if (abortControllerRef.current === controller) {
        abortControllerRef.current = null;
      }
      setIsLoading(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  };

  const canSend = Boolean(inputValue.trim() || selectedImages.length);

  return (
    <div className="chat-shell">
      <aside className="session-sidebar">
        <button className="new-session-btn" onClick={startNewSession} disabled={isLoading}>
          新对话
        </button>
        <div className="session-list">
          {sessions.map((session) => (
            <button
              key={session.id}
              className={`session-item ${session.id === activeSessionId ? 'active' : ''}`}
              onClick={() => !isLoading && setActiveSessionId(session.id)}
            >
              <span>{session.title}</span>
              <span
                className="session-delete"
                role="button"
                tabIndex={0}
                onClick={(event) => {
                  event.stopPropagation();
                  removeSession(session.id);
                }}
              >
                x
              </span>
            </button>
          ))}
        </div>
      </aside>

      <div className="chat-container">
        <div className="chat-header">
          <h1>AI Chat Assistant</h1>
          <span className="location-status">{locationStatus}</span>
          <button className="tool-switch-btn" onClick={onOpenImageAgent}>
            图像生成
          </button>
          <button className="logout-btn" onClick={onLogout}>
            退出登录
          </button>
        </div>
        <div className="chat-messages">
          {messages.map((message) => (
            <div key={message.id} className={`message ${message.sender}`}>
              <div className="message-content">
                {Boolean(message.images?.length) && (
                  <div className="message-images">
                    {message.images?.map((image) => (
                      <img src={image.url} alt={image.name} key={image.id} />
                    ))}
                  </div>
                )}
                {!message.text ? (
                  <span className="typing-indicator">
                    <span className="typing-dot"></span>
                    <span className="typing-dot"></span>
                    <span className="typing-dot"></span>
                  </span>
                ) : (
                  <MarkdownContent text={message.text} />
                )}
                {message.sender === 'bot' && message.status && (
                  <div className="task-status">{message.status}</div>
                )}
                {message.sender === 'bot' && Boolean(message.tools?.length) && (
                  <div className="tool-trace">
                    {message.tools?.map((tool) => (
                      <div className={`tool-item ${tool.status}`} key={tool.id}>
                        <span>{tool.status === 'running' ? '运行中' : '完成'}</span>
                        <strong>{tool.name}</strong>
                        {tool.content && <small>{tool.content}</small>}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ))}
          <div ref={messagesEndRef} />
        </div>
        <div className="chat-input">
          {Boolean(selectedImages.length) && (
            <div className="image-preview-strip">
              {selectedImages.map((image) => (
                <div className="image-preview" key={image.id}>
                  <img src={image.url} alt={image.name} />
                  <button type="button" onClick={() => removeImage(image.id)} aria-label={`移除 ${image.name}`}>
                    x
                  </button>
                </div>
              ))}
            </div>
          )}
          {imageError && <div className="image-error">{imageError}</div>}
          <div className="chat-input-row">
            <input
              ref={fileInputRef}
              className="image-file-input"
              type="file"
              accept="image/*"
              multiple
              onChange={handleImageChange}
              disabled={isLoading || selectedImages.length >= MAX_IMAGE_COUNT}
            />
            <button
              className="attach-btn"
              type="button"
              onClick={() => fileInputRef.current?.click()}
              disabled={isLoading || selectedImages.length >= MAX_IMAGE_COUNT}
            >
              图片
            </button>
            <textarea
              value={inputValue}
              onChange={(e) => setInputValue(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="输入消息，或上传图片后直接发送"
              disabled={isLoading}
              rows={1}
            />
            {isLoading ? (
              <button className="stop-btn" onClick={() => abortControllerRef.current?.abort()}>
                中断
              </button>
            ) : (
              <button onClick={sendMessage} disabled={!canSend}>
                发送
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};

export default Chat;
