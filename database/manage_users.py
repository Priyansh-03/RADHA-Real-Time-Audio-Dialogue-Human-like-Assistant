# database/manage_users.py
import argparse, asyncio
from database.database import (
    setup_database, create_user, change_password, list_users, login, logout
)

async def main():
    parser = argparse.ArgumentParser(description="RADHA user manager (terminal-only)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_create = sub.add_parser("create", help="Create a user")
    p_create.add_argument("--username", "-u", required=True)
    p_create.add_argument("--password", "-p", required=True)

    p_pass = sub.add_parser("passwd", help="Change password")
    p_pass.add_argument("--username", "-u", required=True)
    p_pass.add_argument("--old", "-o", required=True)
    p_pass.add_argument("--new", "-n", required=True)

    p_list = sub.add_parser("list", help="List users")

    p_login = sub.add_parser("login", help="Login (set active user)")
    p_login.add_argument("--username", "-u", required=True)
    p_login.add_argument("--password", "-p", required=True)

    p_logout = sub.add_parser("logout", help="Logout (clear active user)")

    args = parser.parse_args()
    await setup_database()

    try:
        if args.cmd == "create":
            ok = await create_user(args.username, args.password)
            print("User created." if ok else "Username already exists (case-insensitive).")
        elif args.cmd == "passwd":
            ok = await change_password(args.username, args.old, args.new)
            print("Password updated." if ok else "Password not changed.")
        elif args.cmd == "list":
            users = await list_users()
            has_local = "local_user" in users
            others = [u for u in users if u != "local_user"]
            print("local_user:", "exists" if has_local else "not created")
            print("others:", ", ".join(others) if others else "none")
        elif args.cmd == "login":
            ok = await login(args.username, args.password)
            print("Logged in." if ok else "Login failed.")
        elif args.cmd == "logout":
            await logout()
            print("Logged out.")
    except Exception as e:
        print("Error:", e)

if __name__ == "__main__":
    asyncio.run(main())
