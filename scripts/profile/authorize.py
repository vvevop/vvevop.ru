"""Однократная авторизация через закрытый канал SSH. Не запускать в веб-сервере."""

import asyncio
import logging
import os
import sys

from telethon import errors

from .telegram_client import STATE, USERNAME, new_client


async def authorize():
    client = new_client()
    try:
        await client.connect()
        if not await client.is_user_authorized():
            if "--password" in sys.argv:
                await client.sign_in(password=sys.stdin.read().rstrip("\r\n"))
            else:
                for _ in range(20):
                    qr = await client.qr_login()
                    print(qr.url, flush=True)
                    try:
                        await qr.wait()
                        break
                    except asyncio.TimeoutError:
                        continue
                else:
                    return "EXPIRED"

        me = await client.get_me()
        if not me or me.bot:
            return "NO_ACCOUNT"
        target = await client.get_entity(USERNAME)
        if target.id == me.id:
            await client.log_out()
            return "WRONG_ACCOUNT"
        if target.bot or not target.access_hash:
            return "INVALID_TARGET"
        # Закрепляем владельца профиля по ID, чтобы смена владельца ника
        # не переключила индикатор на другого человека.
        target_file = STATE / "owner.id"
        if target_file.exists() and int(target_file.read_text()) != target.id:
            return "OWNER_CHANGED"
        target_file.write_text(str(target.id))
        return "AUTHORIZED"
    finally:
        await client.disconnect()


if __name__ == "__main__":
    os.umask(0o077)
    logging.disable(logging.CRITICAL)
    try:
        print(asyncio.run(authorize()), flush=True)
    except errors.SessionPasswordNeededError:
        print("PASSWORD_REQUIRED")
    except errors.PasswordHashInvalidError:
        print("INVALID_PASSWORD")
    except errors.FloodWaitError as exc:
        print("WAIT", exc.seconds)
    except Exception as exc:
        print("ERROR", type(exc).__name__)
