export interface LoginRequest {
  username: string;
  password: string;
}

export interface RegisterRequest {
  username: string;
  password: string;
  email?: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
}

export interface ChatRequest {
  prompt: string;
  session_id?: number;
  location?: UserLocation;
  images?: string[];
}

export type StreamEventType = 'text' | 'status' | 'tool_start' | 'tool_end' | 'error' | 'done';

export interface StreamEvent {
  type: StreamEventType;
  content?: string;
  name?: string;
}

export interface ChatMessage {
  id: number;
  role: 'user' | 'assistant';
  content: string;
  created_at: string;
}

export interface MessageListResponse {
  messages: ChatMessage[];
}

export interface ChatSession {
  id: number;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface ChatSessionResponse {
  session: ChatSession;
}

export interface ChatSessionListResponse {
  sessions: ChatSession[];
}

export interface UserLocation {
  latitude: number;
  longitude: number;
  accuracy?: number;
  address?: string;
}

export interface ImageAgentRequest {
  prompt: string;
  size: string;
  quality: string;
  max_iterations: number;
}

export interface ImageAgentEvaluation {
  passed: boolean;
  score: number;
  reason: string;
  missing_terms: string[];
}

export interface ImageAgentResponse {
  prompt: string;
  enhanced_prompt: string;
  final_prompt: string;
  image: string;
  model: string;
  iterations: number;
  evaluation: ImageAgentEvaluation;
  steps: string[];
}
