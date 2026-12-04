# meta developer: @YourUsername
# meta name: AnyDeckAuto
# meta description: Автоматизация для @anydeck_bot
# meta version: 1.3.0

import asyncio
import re
import logging

from telethon import events
from telethon.tl.types import Message, ReplyInlineMarkup

from .. import loader, utils

logger = logging.getLogger(__name__)

@loader.tds
class AnyDeckAutoMod(loader.Module):
    """Модуль для автоматизации @anydeck_bot"""

    strings = {
        "name": "AnyDeckAuto",
        "started": "<emoji document_id=5312383351217201533>✅</emoji> <b>Автоматизация запущена!</b>",
        "stopped": "<emoji document_id=5210952531676504517>❌</emoji> <b>Автоматизация остановлена.</b>",
        "already_running": "<emoji document_id=5210952531676504517>⚠️</emoji> Автоматизация уже запущена.",
        "not_running": "<emoji document_id=5210952531676504517>⚠️</emoji> Автоматизация не запущена.",
    }

    def __init__(self):
        self.bot_username = "@anydeck_bot"
        self.task = None
        self.is_running = False
        
        # Флаги состояний
        self.arena_waiting = False
        self.card_waiting = False

    async def client_ready(self, client, db):
        self.client = client
        self.db = db

    async def on_unload(self):
        self.is_running = False
        if self.task:
            self.task.cancel()

    @loader.command()
    async def adstart(self, message: Message):
        """Запустить автоматизацию"""
        if self.is_running:
            return await utils.answer(message, self.strings("already_running"))
        
        self.is_running = True
        self.task = asyncio.create_task(self.main_loop())
        await utils.answer(message, self.strings("started"))

    @loader.command()
    async def adstop(self, message: Message):
        """Остановить автоматизацию"""
        if not self.is_running:
            return await utils.answer(message, self.strings("not_running"))
        
        self.is_running = False
        if self.task:
            self.task.cancel()
            self.task = None
        await utils.answer(message, self.strings("stopped"))

    async def main_loop(self):
        """Основной цикл работы"""
        logger.info("AnyDeckAuto loop started")
        while self.is_running:
            try:
                # 1. Проверяем арену (КНОПКИ)
                if not self.arena_waiting:
                    logger.info("Checking Arena...")
                    await self.do_arena()
                    self.arena_waiting = True

                # 2. Проверяем карты (ТЕКСТ)
                if not self.card_waiting:
                    logger.info("Checking Cards...")
                    await self.client.send_message(self.bot_username, "Получить карту")
                    self.card_waiting = True

                await asyncio.sleep(10)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in main loop: {e}")
                await asyncio.sleep(30)

    async def do_arena(self):
        """Нажимает кнопки для арены по callback_data"""
        # 1. Получаем последнее сообщение от бота
        messages = await self.client.get_messages(self.bot_username, limit=5)
        msg_with_btn = None
        
        for msg in messages:
            if msg.reply_markup and isinstance(msg.reply_markup, ReplyInlineMarkup):
                msg_with_btn = msg
                break
        
        if not msg_with_btn:
            logger.warning("No message with buttons found for Arena.")
            return

        # 2. Ищем кнопку arena_main и нажимаем
        clicked_main = False
        for row in msg_with_btn.reply_markup.rows:
            for button in row.buttons:
                if hasattr(button, 'data') and button.data and button.data.decode('utf-8').startswith('arena_main'):
                    await button.click()
                    clicked_main = True
                    await asyncio.sleep(2) # Ждем ответа от бота
                    break
            if clicked_main:
                break

        if not clicked_main:
            logger.warning("Button 'arena_main' not found.")
            return

        # 3. Получаем новое сообщение и ищем кнопку arena_attack
        messages = await self.client.get_messages(self.bot_username, limit=5)
        msg_with_btn = None
        for msg in messages:
            if msg.reply_markup and isinstance(msg.reply_markup, ReplyInlineMarkup):
                msg_with_btn = msg
                break
        
        if msg_with_btn:
            clicked_attack = False
            for row in msg_with_btn.reply_markup.rows:
                for button in row.buttons:
                    if hasattr(button, 'data') and button.data and button.data.decode('utf-8').startswith('arena_attack'):
                        await button.click()
                        clicked_attack = True
                        await asyncio.sleep(2)
                        break
                if clicked_attack:
                    break
            
            if not clicked_attack:
                logger.warning("Button 'arena_attack' not found.")
            else:
                # Если нашли и нажали кнопку атаки, отправляем "Дек"
                # (предполагается, что бой начинается после отправки дека)
                await asyncio.sleep(3) 
                await self.client.send_message(self.bot_username, "Дек")

    async def parse_time_to_seconds(self, text: str) -> int:
        """Парсит время вида '4ч. 37м. 59с.' в секунды"""
        hours = re.search(r'(\d+)\s*ч', text)
        minutes = re.search(r'(\d+)\s*м', text)
        seconds = re.search(r'(\d+)\s*с', text)

        total_seconds = 0
        if hours:
            total_seconds += int(hours.group(1)) * 3600
        if minutes:
            total_seconds += int(minutes.group(1)) * 60
        if seconds:
            total_seconds += int(seconds.group(1))
        
        return total_seconds

    @loader.watcher(from_id="anydeck_bot")
    async def watcher(self, message: Message):
        """Ловим сообщения от бота"""
        if not self.is_running:
            return
            
        text = message.raw_text.lower()
        
        # Обработка таймера Арены
        if self.arena_waiting and ("бой на арене" in text or "возвращайся через" in text):
            self.arena_waiting = False
            time_match = re.search(r'(\d+ч\.\s*\d+м\.\s*\d+с\.|\d+м\.\s*\d+с\.|\d+с\.)', text)
            if time_match:
                seconds = self.parse_time_to_seconds(time_match.group(1))
                logger.info(f"Arena cooldown detected: {seconds} seconds.")
                asyncio.create_task(self.arena_timer(seconds))
            else:
                asyncio.create_task(self.retry_arena())

        # Обработка таймера Карт (текст)
        if self.card_waiting and ("получить карту" in text or "возвращайся через" in text or "следующая карта" in text):
            self.card_waiting = False
            time_match = re.search(r'(\d+ч\.\s*\d+м\.\s*\d+с\.|\d+м\.\s*\d+с\.|\d+с\.)', text)
            if time_match:
                seconds = self.parse_time_to_seconds(time_match.group(1))
                logger.info(f"Card cooldown detected: {seconds} seconds.")
                asyncio.create_task(self.card_timer(seconds))
            else:
                logger.info("Card received! Setting timer for 2 hours.")
                asyncio.create_task(self.card_timer(7200))

    async def arena_timer(self, seconds):
        logger.info(f"Arena timer started for {seconds}s")
        await asyncio.sleep(seconds + 5)
        if self.is_running:
            logger.info("Arena timer finished, starting fight.")
            await self.do_arena()
            self.arena_waiting = True

    async def card_timer(self, seconds):
        logger.info(f"Card timer started for {seconds}s")
        await asyncio.sleep(seconds + 5)
        if self.is_running:
            logger.info("Card timer finished, getting card.")
            await self.client.send_message(self.bot_username, "Получить карту")
            self.card_waiting = True

    async def retry_arena(self):
        await asyncio.sleep(60)
        if self.is_running and not self.arena_waiting:
            await self.do_arena()
            self.arena_waiting = True
