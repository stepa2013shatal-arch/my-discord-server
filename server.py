import asyncio
import websockets
import json
import sqlite3
import os

PORT = int(os.environ.get("PORT", 12345))
CONNECTED_USERS = {}

conn = sqlite3.connect('users.db', check_same_thread=False)
cursor = conn.cursor()
cursor.execute('''
    CREATE TABLE IF NOT EXISTS users (
        login TEXT PRIMARY KEY,
        password TEXT
    )
''')
conn.commit()

async def broadcast_user_list():
    cursor.execute('SELECT login FROM users')
    all_users = [row[0] for row in cursor.fetchall()]
    online_users = list(CONNECTED_USERS.keys())
    
    msg = json.dumps({
        "type": "users_list",
        "all": all_users,
        "online": online_users
    })
    for ws in list(CONNECTED_USERS.values()):
        try:
            await ws.send(msg)
        except:
            pass

async def handle_client(websocket):
    login = None
    try:
        async for message in websocket:
            data = json.loads(message)
            msg_type = data.get("type")

            # 1. Авторизация / Регистрация
            if msg_type == "auth":
                action = data.get("action")
                login = data.get("login", "").strip()
                password = data.get("password", "").strip()

                if action == "register":
                    cursor.execute('SELECT login FROM users WHERE login = ?', (login,))
                    if cursor.fetchone():
                        await websocket.send(json.dumps({"status": "error", "msg": "Логин уже занят!"}))
                    else:
                        cursor.execute('INSERT INTO users VALUES (?, ?)', (login, password))
                        conn.commit()
                        CONNECTED_USERS[login] = websocket
                        await websocket.send(json.dumps({"status": "ok"}))
                        await broadcast_user_list()

                elif action == "login":
                    cursor.execute('SELECT * FROM users WHERE login = ? AND password = ?', (login, password))
                    if cursor.fetchone():
                        CONNECTED_USERS[login] = websocket
                        await websocket.send(json.dumps({"status": "ok"}))
                        await broadcast_user_list()
                    else:
                        await websocket.send(json.dumps({"status": "error", "msg": "Неверный логин или пароль!"}))

            # 2. Функция АДМИНА: Удаление аккаунта
            elif msg_type == "delete_user":
                if login == "admin":  # Только админ имеет право удалять
                    target = data.get("target")
                    if target and target != "admin":
                        # Удаляем из БД
                        cursor.execute('DELETE FROM users WHERE login = ?', (target,))
                        conn.commit()

                        # Если пользователь был в сети — выкидываем его
                        if target in CONNECTED_USERS:
                            target_ws = CONNECTED_USERS[target]
                            try:
                                await target_ws.send(json.dumps({
                                    "type": "kicked",
                                    "msg": "Ваш аккаунт был удален администратором!"
                                }))
                                await target_ws.close()
                            except:
                                pass

                        await broadcast_user_list()

            # 3. Личные сообщения (DM)
            elif msg_type == "dm_chat":
                target = data.get("target")
                text = data.get("text", "").strip()
                if target in CONNECTED_USERS:
                    await CONNECTED_USERS[target].send(json.dumps({
                        "type": "dm_chat",
                        "from": login,
                        "text": text
                    }))

            # 4. Звонки
            elif msg_type in ["call_request", "call_response", "call_end", "audio_data"]:
                target = data.get("target")
                data["from"] = login
                if target and target in CONNECTED_USERS:
                    await CONNECTED_USERS[target].send(json.dumps(data))

    except Exception:
        pass
    finally:
        if login and login in CONNECTED_USERS:
            del CONNECTED_USERS[login]
            await broadcast_user_list()

async def main():
    print(f"Сервер Discord Mini 2.0 с АДМИНКОЙ работает на порту {PORT}...")
    async with websockets.serve(handle_client, "0.0.0.0", PORT):
        await asyncio.Future()

if __name__ == "__main__":
    asyncio.run(main())