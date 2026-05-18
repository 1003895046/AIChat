import { useState, useEffect } from 'react';
import './App.css';
import Chat from './components/Chat';
import Login from './components/Login';

function App() {
  const [token, setToken] = useState<string | null>(null);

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
    localStorage.removeItem('chat_token');
  };

  return (
    <div className="App">
      {token ? (
        <Chat token={token} onLogout={handleLogout} />
      ) : (
        <Login onLogin={handleLogin} />
      )}
    </div>
  );
}

export default App;