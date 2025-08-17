# main.py
import asyncio
from getpass import getpass
from dotenv import load_dotenv

from livekit import agents
from livekit.agents import AgentSession, Agent, RoomInputOptions
from livekit.plugins import google, noise_cancellation

from automation import get_automation_tools
from prompt import behaviour_prompt, reply_prompts
from database.database import (
    setup_database, load_active_user,
    list_users, create_user, login,        # terminal-only ops
    whoami, remember, recall,              # voice tools
    ACTIVE_USER, recent_memories           # <-- import recent_memories and ACTIVE_USER
)

load_dotenv()


def _choice(prompt_text: str, valid: set[str]) -> str:
    while True:
        pick = input(prompt_text).strip()
        if pick in valid:
            return pick
        print("Invalid choice. Try again.")


def _with_memory_context(base_instructions: str, user: str | None, notes: list[str]) -> str:
    """
    Build a private memory block to append to the system instructions.
    Keep it compact; tell the model not to recite verbatim.
    """
    if not user or not notes:
        return base_instructions

    # Cap to keep instructions small
    max_notes = 12
    notes = notes[:max_notes]

    mem_lines = "\n".join(f"• {n}" for n in notes)
    memory_block = (
        "\n\n[USER MEMORY CONTEXT]\n"
        f"- Active user: {user}\n"
        "- Recent notes (use as private context; do NOT recite verbatim unless asked to recall):\n"
        f"{mem_lines}\n"
    )
    return base_instructions + memory_block


class Assistant(Agent):
    def __init__(self, instructions: str) -> None:
        super().__init__(
            instructions=instructions,
            tools=[whoami, remember, recall, *get_automation_tools()],
        )


def _choice_number(max_n: int) -> int:
    while True:
        raw = input("Enter number: ").strip()
        if raw.isdigit():
            i = int(raw)
            if 1 <= i <= max_n:
                return i
        print("Invalid selection. Try again.")


async def _auth_flow() -> None:
    """Run terminal Sign In / Sign Up before starting RADHA."""
    await setup_database()

    while True:
        print("\n=== RADHA ===")
        print("1) Sign In")
        print("2) Sign Up")
        sel = _choice("Choose (1/2): ", {"1", "2"})

        if sel == "1":
            users = await list_users()
            if not users:
                print("No users yet. Please Sign Up first.\n")
                continue

            print("\nSelect user:")
            for i, u in enumerate(users, start=1):
                print(f"{i}) {u}")

            idx = _choice_number(len(users))
            uname = users[idx - 1]

            pwd = getpass(f"Password for '{uname}': ")
            try:
                ok = await login(uname, pwd)
                if ok:
                    print("Login successful.\n")
                    return
                print("Login failed. Try again.\n")
            except Exception as e:
                print("Error:", e)

        else:
            print("\n=== Create New User ===")
            uname = input("New username: ").strip()
            pwd1 = getpass("Password (min 6 chars): ")
            pwd2 = getpass("Confirm password: ")
            if pwd1 != pwd2:
                print("Passwords do not match. Try again.\n")
                continue

            try:
                created = await create_user(uname, pwd1)
                if not created:
                    print("Username already exists (case-insensitive). Try again.\n")
                    continue
                ok = await login(uname, pwd1)
                if ok:
                    print("User created and logged in.\n")
                    return
                print("Login failed after sign up. Try again.\n")
            except Exception as e:
                print("Error:", e)


async def entrypoint(ctx: agents.JobContext):
    # Load the ACTIVE_USER cache from DB (set during login)
    await load_active_user()

    # Pull recent notes for the active user to seed the system prompt
    user = ACTIVE_USER
    notes = await recent_memories(user, limit=12) if user else []
    runtime_instructions = _with_memory_context(behaviour_prompt, user, notes)

    session = AgentSession(llm=google.beta.realtime.RealtimeModel(voice="Aoede"))

    await session.start(
        room=ctx.room,
        agent=Assistant(instructions=runtime_instructions),  # pass enriched instructions
        room_input_options=RoomInputOptions(
            noise_cancellation=noise_cancellation.BVC(),
            video_enabled=True  # set False for audio-only
        ),
    )

    await ctx.connect()
    await asyncio.sleep(0.3)  # small buffer for audio readiness

    # Kick off with your normal startup lines (optional; you can remove if you prefer silence)
    await session.generate_reply(instructions=reply_prompts)


if __name__ == "__main__":
    # 1) Terminal auth first
    asyncio.run(_auth_flow())

    # 2) Then start RADHA (run: python main.py console)
    agents.cli.run_app(agents.WorkerOptions(entrypoint_fnc=entrypoint))
