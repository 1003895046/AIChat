import { useState, useEffect } from 'react';
import './App.css';
import Chat from './components/Chat';
import ImageAgent from './components/ImageAgent';
import Login from './components/Login';

function App() {
  const [token, setToken] = useState<string | null>(null);
  const [mode, setMode] = useState<'chat' | 'image'>('chat');

  useEffect(() => {
    const savedToken = localStorage.getItem('chat_token');
    if (savedToken) {
      setToken(savedToken);
    }
  }, []);

  const handleLogin = (newToken: string) => {
    setToken(newToken);
    localStorage.setItem('chat_token', newToken);
  };

  const handleLogout = () => {
    setToken(null);
    setMode('chat');
    localStorage.removeItem('chat_token');
  };

  return (
    <div className="App">
      {token ? (
        mode === 'chat' ? (
          <Chat token={token} onLogout={handleLogout} onOpenImageAgent={() => setMode('image')} />
        ) : (
          <ImageAgent token={token} onBackToChat={() => setMode('chat')} onLogout={handleLogout} />
        )
      ) : (
        <Login onLogin={handleLogin} />
      )}
    </div>
  );
}

export default App;
