import axiosInstance from './axios';
import type {
  LoginRequest,
  LoginResponse,
  ChatRequest,
  StreamEvent,
  ChatSessionListResponse,
  ChatSessionResponse,
  RegisterRequest,
  MessageListResponse,
  ImageAgentRequest,
  ImageAgentResponse,
} from './types';

export async function login(data: LoginRequest): Promise<LoginResponse> {
  const response = await axiosInstance.post<LoginResponse>('/auth/login', data);
  return response.data;
}

export async function register(data: RegisterRequest): Promise<LoginResponse> {
  const response = await axiosInstance.post<LoginResponse>('/auth/register', data);
  return response.data;
}

export async function streamChat(
  data: ChatRequest,
  token: string,
  onEvent: (event: StreamEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch('/api/v1/chat/stream', {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${token}`,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(data),
    signal,
  });

  if (!response.ok || !response.body) {
    throw new Error(`Chat request failed: ${response.status}`);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';

  const flushLine = (line: string) => {
    if (!line.trim()) return;
    try {
      onEvent(JSON.parse(line) as StreamEvent);
    } catch {
      onEvent({ type: 'text', content: line });
    }
  };

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split('\n');
    buffer = lines.pop() ?? '';
    lines.forEach(flushLine);
  }

  buffer += decoder.decode();
  flushLine(buffer);
}

export async function getMessages(token: string, sessionId?: number): Promise<MessageListResponse> {
  const response = await axiosInstance.get<MessageListResponse>('/chat/messages', {
    headers: {
      Authorization: `Bearer ${token}`,
    },
    params: sessionId ? { session_id: sessionId } : undefined,
  });
  return response.data;
}

export async function getSessions(token: string): Promise<ChatSessionListResponse> {
  const response = await axiosInstance.get<ChatSessionListResponse>('/chat/sessions', {
    headers: {
      Authorization: `Bearer ${token}`,
    },
  });
  return response.data;
}

export async function createSession(token: string): Promise<ChatSessionResponse> {
  const response = await axiosInstance.post<ChatSessionResponse>(
    '/chat/sessions',
    {},
    {
      headers: {
        Authorization: `Bearer ${token}`,
      },
    },
  );
  return response.data;
}

export async function deleteSession(token: string, sessionId: number): Promise<void> {
  await axiosInstance.delete(`/chat/sessions/${sessionId}`, {
    headers: {
      Authorization: `Bearer ${token}`,
    },
  });
}

export async function generateAgentImage(
  data: ImageAgentRequest,
  token: string,
): Promise<ImageAgentResponse> {
  const response = await axiosInstance.post<ImageAgentResponse>('/image-agent/generate', data, {
    headers: {
      Authorization: `Bearer ${token}`,
    },
    timeout: 180000,
  });
  return response.data;
}
