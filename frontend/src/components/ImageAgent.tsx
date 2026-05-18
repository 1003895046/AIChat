import React, { useState } from 'react';
import { generateAgentImage } from '../api';
import type { ImageAgentResponse } from '../api/types';

interface ImageAgentProps {
  token: string;
  onBackToChat: () => void;
  onLogout: () => void;
}

const ImageAgent: React.FC<ImageAgentProps> = ({ token, onBackToChat, onLogout }) => {
  const [prompt, setPrompt] = useState('一个自然微笑的年轻女性人像，咖啡馆窗边');
  const [size, setSize] = useState('1024x1024');
  const [quality, setQuality] = useState('high');
  const [maxIterations, setMaxIterations] = useState(2);
  const [result, setResult] = useState<ImageAgentResponse | null>(null);
  const [error, setError] = useState('');
  const [isLoading, setIsLoading] = useState(false);

  const runAgent = async () => {
    const cleanPrompt = prompt.trim();
    if (!cleanPrompt || isLoading) return;

    setIsLoading(true);
    setError('');
    setResult(null);

    try {
      const data = await generateAgentImage(
        {
          prompt: cleanPrompt,
          size,
          quality,
          max_iterations: maxIterations,
        },
        token,
      );
      setResult(data);
    } catch {
      setError('图像生成失败，请检查模型通道是否支持 gpt-image-2。');
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="image-agent-shell">
      <div className="image-agent-header">
        <div>
          <h1>Agentic Image Studio</h1>
          <p>理解需求、增强提示词、生成图片、评估结果并自动迭代。</p>
        </div>
        <div className="image-agent-actions">
          <button type="button" onClick={onBackToChat}>返回聊天</button>
          <button type="button" onClick={onLogout}>退出登录</button>
        </div>
      </div>

      <div className="image-agent-body">
        <section className="image-agent-panel">
          <label htmlFor="image-prompt">图像描述</label>
          <textarea
            id="image-prompt"
            value={prompt}
            onChange={(event) => setPrompt(event.target.value)}
            placeholder="描述你想生成的人像、场景、表情、服装或氛围"
            rows={7}
          />

          <div className="image-agent-controls">
            <label>
              尺寸
              <select value={size} onChange={(event) => setSize(event.target.value)}>
                <option value="1024x1024">1024 x 1024</option>
                <option value="1024x1536">1024 x 1536</option>
                <option value="1536x1024">1536 x 1024</option>
              </select>
            </label>
            <label>
              质量
              <select value={quality} onChange={(event) => setQuality(event.target.value)}>
                <option value="high">high</option>
                <option value="medium">medium</option>
                <option value="low">low</option>
              </select>
            </label>
            <label>
              迭代
              <input
                type="number"
                min="1"
                max="3"
                value={maxIterations}
                onChange={(event) => setMaxIterations(Number(event.target.value))}
              />
            </label>
          </div>

          {error && <div className="image-agent-error">{error}</div>}

          <button
            className="image-agent-submit"
            type="button"
            onClick={runAgent}
            disabled={!prompt.trim() || isLoading}
          >
            {isLoading ? '生成中...' : '开始生成'}
          </button>
        </section>

        <section className="image-agent-output">
          {isLoading && <div className="image-agent-empty">正在执行 Agentic 生成流程...</div>}
          {!isLoading && !result && <div className="image-agent-empty">生成结果会显示在这里。</div>}
          {result && (
            <>
              <div className="generated-image-wrap">
                <img src={result.image} alt={result.prompt} />
              </div>
              <div className="image-agent-meta">
                <div>
                  <strong>{result.model}</strong>
                  <span>{result.iterations} 次迭代</span>
                  <span>{result.evaluation.score}/100</span>
                </div>
                <p>{result.evaluation.reason}</p>
              </div>
              <details open>
                <summary>增强后的 Prompt</summary>
                <p>{result.enhanced_prompt}</p>
              </details>
              <details>
                <summary>最终 Prompt</summary>
                <p>{result.final_prompt}</p>
              </details>
              <div className="image-agent-steps">
                {result.steps.map((step, index) => (
                  <span key={`${step}-${index}`}>{step}</span>
                ))}
              </div>
            </>
          )}
        </section>
      </div>
    </div>
  );
};

export default ImageAgent;
