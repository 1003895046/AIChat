import mysql.connector
from mysql.connector import pooling
from app.common.config import config
import hashlib

db_host = config.DB_HOST
db_port = 3306
if ":" in db_host:
    db_host, db_port_str = db_host.split(":")
    db_port = int(db_port_str)

try:
    connection_pool = pooling.MySQLConnectionPool(
        pool_name="chat_pool",
        pool_size=5,
        host=db_host,
        port=db_port,
        user=config.DB_USER,
        password=config.DB_PASSWORD,
        database=config.DB_NAME
    )
    DB_AVAILABLE = True
    print("[INFO] Database connected successfully: %s:%s/%s" % (db_host, db_port, config.DB_NAME))
except Exception as e:
    connection_pool = None
    DB_AVAILABLE = False
    print("[WARNING] Database connection failed, using mock mode: %s" % str(e))


def init_database():
    if not DB_AVAILABLE:
        return
    try:
        conn = connection_pool.get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INT AUTO_INCREMENT PRIMARY KEY,
                username VARCHAR(50) UNIQUE NOT NULL,
                password VARCHAR(255) NOT NULL,
                email VARCHAR(100),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS chat_sessions (
                id INT AUTO_INCREMENT PRIMARY KEY,
                user_id INT NOT NULL,
                title VARCHAR(120) NOT NULL DEFAULT '新对话',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INT AUTO_INCREMENT PRIMARY KEY,
                user_id INT NOT NULL,
                session_id INT NULL,
                role ENUM('user', 'assistant') NOT NULL,
                content TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id),
                FOREIGN KEY (session_id) REFERENCES chat_sessions(id) ON DELETE CASCADE
            )
        """)

        _ensure_session_column(cursor)

        cursor.execute("SELECT COUNT(*) FROM users")
        if cursor.fetchone()[0] == 0:
            cursor.execute("""
                INSERT INTO users (username, password, email)
                VALUES ('admin', SHA2('password123', 256), 'admin@example.com')
            """)

        _migrate_legacy_messages(cursor)

        conn.commit()
        cursor.close()
        conn.close()
    except Exception as e:
        print("[ERROR] Failed to initialize database: %s" % str(e))


_in_memory_users = {}
_in_memory_sessions = {}
_in_memory_messages = {}
_next_session_id = 1
_next_message_id = 1


def _ensure_session_column(cursor):
    cursor.execute(
        """
        SELECT COUNT(*)
        FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = %s
          AND TABLE_NAME = 'messages'
          AND COLUMN_NAME = 'session_id'
        """,
        (config.DB_NAME,)
    )
    if cursor.fetchone()[0] == 0:
        cursor.execute("ALTER TABLE messages ADD COLUMN session_id INT NULL AFTER user_id")
        cursor.execute(
            "ALTER TABLE messages ADD CONSTRAINT fk_messages_session "
            "FOREIGN KEY (session_id) REFERENCES chat_sessions(id) ON DELETE CASCADE"
        )


def _migrate_legacy_messages(cursor):
    cursor.execute(
        """
        SELECT DISTINCT user_id
        FROM messages
        WHERE session_id IS NULL
        """
    )
    user_ids = [row[0] for row in cursor.fetchall()]
    for user_id in user_ids:
        cursor.execute(
            "INSERT INTO chat_sessions (user_id, title) VALUES (%s, %s)",
            (user_id, "历史对话")
        )
        session_id = cursor.lastrowid
        cursor.execute(
            "UPDATE messages SET session_id = %s WHERE user_id = %s AND session_id IS NULL",
            (session_id, user_id)
        )


def create_user(username: str, password: str, email: str = None) -> int:
    if not DB_AVAILABLE:
        hashed_password = hashlib.sha256(password.encode()).hexdigest()
        user_id = len(_in_memory_users) + 2
        _in_memory_users[username] = {
            "id": user_id,
            "username": username,
            "password": hashed_password,
            "email": email
        }
        print("[INFO] Mock mode: User %s registered successfully" % username)
        return user_id

    hashed_password = hashlib.sha256(password.encode()).hexdigest()
    conn = connection_pool.get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "INSERT INTO users (username, password, email) VALUES (%s, %s, %s)",
            (username, hashed_password, email)
        )
        conn.commit()
        user_id = cursor.lastrowid
        print("[INFO] User %s registered successfully" % username)
        return user_id
    except mysql.connector.Error as e:
        if e.errno == 1062:
            raise Exception("Username already exists")
        raise
    finally:
        cursor.close()
        conn.close()


def get_user_by_username(username: str):
    if not DB_AVAILABLE:
        if username == "admin":
            return {"id": 1, "username": "admin", "password": "ef92b778bafe771e89245b89ecbc08a44a4e166c06659911881f383d4473e94f", "email": "admin@example.com"}
        return _in_memory_users.get(username)
    conn = connection_pool.get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM users WHERE username = %s", (username,))
    user = cursor.fetchone()
    cursor.close()
    conn.close()
    return user


def get_user_id(username: str) -> int:
    if not DB_AVAILABLE:
        user = _in_memory_users.get(username)
        return user["id"] if user else 1
    conn = connection_pool.get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM users WHERE username = %s", (username,))
    result = cursor.fetchone()
    cursor.close()
    conn.close()
    return result[0] if result else None


def _format_session(session):
    if not session:
        return None
    return {
        "id": session["id"],
        "title": session["title"],
        "created_at": str(session["created_at"]),
        "updated_at": str(session["updated_at"]),
    }


def create_chat_session(user_id: int, title: str = "新对话"):
    global _next_session_id
    if not DB_AVAILABLE:
        session = {
            "id": _next_session_id,
            "user_id": user_id,
            "title": title,
            "created_at": "",
            "updated_at": "",
        }
        _next_session_id += 1
        _in_memory_sessions.setdefault(user_id, []).append(session)
        _in_memory_messages[session["id"]] = []
        return _format_session(session)

    conn = connection_pool.get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        "INSERT INTO chat_sessions (user_id, title) VALUES (%s, %s)",
        (user_id, title)
    )
    conn.commit()
    session_id = cursor.lastrowid
    cursor.execute(
        """
        SELECT id, title, created_at, updated_at
        FROM chat_sessions
        WHERE id = %s AND user_id = %s
        """,
        (session_id, user_id)
    )
    session = cursor.fetchone()
    cursor.close()
    conn.close()
    return _format_session(session)


def get_chat_sessions(user_id: int):
    if not DB_AVAILABLE:
        sessions = _in_memory_sessions.get(user_id, [])
        return [_format_session(session) for session in reversed(sessions)]

    conn = connection_pool.get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        """
        SELECT id, title, created_at, updated_at
        FROM chat_sessions
        WHERE user_id = %s
        ORDER BY updated_at DESC, id DESC
        """,
        (user_id,)
    )
    sessions = cursor.fetchall()
    cursor.close()
    conn.close()
    return [_format_session(session) for session in sessions]


def get_chat_session(user_id: int, session_id: int):
    if not DB_AVAILABLE:
        for session in _in_memory_sessions.get(user_id, []):
            if session["id"] == session_id:
                return _format_session(session)
        return None

    conn = connection_pool.get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        """
        SELECT id, title, created_at, updated_at
        FROM chat_sessions
        WHERE id = %s AND user_id = %s
        """,
        (session_id, user_id)
    )
    session = cursor.fetchone()
    cursor.close()
    conn.close()
    return _format_session(session)


def get_or_create_chat_session(user_id: int, session_id: int = None):
    if session_id:
        session = get_chat_session(user_id, session_id)
        if session:
            return session
    sessions = get_chat_sessions(user_id)
    if sessions:
        return sessions[0]
    return create_chat_session(user_id)


def update_chat_session_title(user_id: int, session_id: int, title: str):
    title = title.strip()[:120] or "新对话"
    if not DB_AVAILABLE:
        for session in _in_memory_sessions.get(user_id, []):
            if session["id"] == session_id:
                session["title"] = title
                return
        return

    conn = connection_pool.get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE chat_sessions SET title = %s WHERE id = %s AND user_id = %s",
        (title, session_id, user_id)
    )
    conn.commit()
    cursor.close()
    conn.close()


def touch_chat_session(user_id: int, session_id: int):
    if not DB_AVAILABLE:
        return
    conn = connection_pool.get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE chat_sessions SET updated_at = CURRENT_TIMESTAMP WHERE id = %s AND user_id = %s",
        (session_id, user_id)
    )
    conn.commit()
    cursor.close()
    conn.close()


def delete_chat_session(user_id: int, session_id: int):
    if not DB_AVAILABLE:
        _in_memory_sessions[user_id] = [
            session for session in _in_memory_sessions.get(user_id, [])
            if session["id"] != session_id
        ]
        _in_memory_messages.pop(session_id, None)
        return

    conn = connection_pool.get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM chat_sessions WHERE id = %s AND user_id = %s", (session_id, user_id))
    conn.commit()
    cursor.close()
    conn.close()


def save_message(user_id: int, role: str, content: str, session_id: int = None):
    global _next_message_id
    if not DB_AVAILABLE:
        if session_id is None:
            session = get_or_create_chat_session(user_id)
            session_id = session["id"]
        _in_memory_messages.setdefault(session_id, []).append({
            "id": _next_message_id,
            "role": role,
            "content": content,
            "created_at": "",
        })
        _next_message_id += 1
        return
    try:
        conn = connection_pool.get_connection()
        cursor = conn.cursor()
        if session_id is None:
            session = get_or_create_chat_session(user_id)
            session_id = session["id"]
        cursor.execute(
            "INSERT INTO messages (user_id, session_id, role, content) VALUES (%s, %s, %s, %s)",
            (user_id, session_id, role, content)
        )
        cursor.execute(
            "UPDATE chat_sessions SET updated_at = CURRENT_TIMESTAMP WHERE id = %s AND user_id = %s",
            (session_id, user_id)
        )
        conn.commit()
        cursor.close()
        conn.close()
    except Exception as e:
        print("[ERROR] Failed to save message: %s" % str(e))


def get_messages(user_id: int, limit: int = 50, session_id: int = None):
    if not DB_AVAILABLE:
        if session_id is None:
            session = get_or_create_chat_session(user_id)
            session_id = session["id"]
        return list(reversed(_in_memory_messages.get(session_id, [])[-limit:]))
    conn = connection_pool.get_connection()
    cursor = conn.cursor(dictionary=True)
    if session_id is None:
        cursor.execute(
            """
            SELECT id, role, content, created_at
            FROM messages
            WHERE user_id = %s
            ORDER BY created_at DESC
            LIMIT %s
            """,
            (user_id, limit)
        )
    else:
        cursor.execute(
            """
            SELECT id, role, content, created_at
            FROM messages
            WHERE user_id = %s AND session_id = %s
            ORDER BY created_at DESC, id DESC
            LIMIT %s
            """,
            (user_id, session_id, limit)
        )
    messages = cursor.fetchall()
    cursor.close()
    conn.close()
    return messages


def count_messages(user_id: int, session_id: int):
    if not DB_AVAILABLE:
        return len(_in_memory_messages.get(session_id, []))
    conn = connection_pool.get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT COUNT(*) FROM messages WHERE user_id = %s AND session_id = %s",
        (user_id, session_id)
    )
    count = cursor.fetchone()[0]
    cursor.close()
    conn.close()
    return count


def clear_messages(user_id: int, session_id: int = None):
    if not DB_AVAILABLE:
        if session_id is None:
            for session in _in_memory_sessions.get(user_id, []):
                _in_memory_messages[session["id"]] = []
        else:
            _in_memory_messages[session_id] = []
        return
    conn = connection_pool.get_connection()
    cursor = conn.cursor()
    if session_id is None:
        cursor.execute("DELETE FROM messages WHERE user_id = %s", (user_id,))
    else:
        cursor.execute("DELETE FROM messages WHERE user_id = %s AND session_id = %s", (user_id, session_id))
    conn.commit()
    cursor.close()
    conn.close()
