import React, { useState } from 'react';
import { login, register } from '../api';

interface LoginProps {
  onLogin: (token: string) => void;
}

interface ApiError {
  response?: {
    data?: {
      detail?: string;
    };
  };
}

const Login: React.FC<LoginProps> = ({ onLogin }) => {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState('');
  const [isRegister, setIsRegister] = useState(false);

  const handleLogin = async () => {
    if (!username || !password) {
      setError('请输入用户名和密码');
      return;
    }

    setIsLoading(true);
    setError('');

    try {
      const data = await login({ username, password });
      onLogin(data.access_token);
    } catch (err) {
      const apiError = err as ApiError;
      if (apiError.response?.data?.detail) {
        setError(apiError.response.data.detail);
      } else {
        setError('用户名或密码错误');
      }
    } finally {
      setIsLoading(false);
    }
  };

  const handleRegister = async () => {
    if (!username || !password) {
      setError('请输入用户名和密码');
      return;
    }

    if (username.length < 3) {
      setError('用户名至少3个字符');
      return;
    }

    if (password.length < 6) {
      setError('密码至少6个字符');
      return;
    }

    setIsLoading(true);
    setError('');

    try {
      const data = await register({ username, password });
      onLogin(data.access_token);
    } catch (err) {
      const apiError = err as ApiError;
      if (apiError.response?.data?.detail) {
        setError(apiError.response.data.detail);
      } else {
        setError('注册失败');
      }
    } finally {
      setIsLoading(false);
    }
  };

  const handleSubmit = () => {
    if (isRegister) {
      handleRegister();
    } else {
      handleLogin();
    }
  };

  const handleKeyPress = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') {
      handleSubmit();
    }
  };

  return (
    <div className="login-container">
      <div className="login-box">
        <div className="login-header">
          <h1>AI Chat Assistant</h1>
          <p>{isRegister ? '注册新账号' : '请登录以继续'}</p>
        </div>
        <div className="login-form">
          {error && <div className="error-message">{error}</div>}
          <div className="form-group">
            <label>用户名</label>
            <input
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              onKeyPress={handleKeyPress}
              placeholder="admin"
              disabled={isLoading}
            />
          </div>
          <div className="form-group">
            <label>密码</label>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              onKeyPress={handleKeyPress}
              placeholder="password123"
              disabled={isLoading}
            />
          </div>
          <button onClick={handleSubmit} disabled={isLoading}>
            {isLoading ? '处理中...' : (isRegister ? '注册' : '登录')}
          </button>
          <button
            onClick={() => {
              setIsRegister(!isRegister);
              setError('');
            }}
            className="link-button"
          >
            {isRegister ? '已有账号？登录' : '没有账号？注册'}
          </button>
        </div>
        {!isRegister && (
          <div className="login-hint">
            <p>测试账号: admin / password123</p>
          </div>
        )}
      </div>
    </div>
  );
};

export default Login;