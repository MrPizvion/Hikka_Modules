# meta developer: @YourUsername (замените на свой)
# meta name: AnyDeckAuto
# meta description: Автоматизация для @anydeck_bot (Арена и Карты)
# meta version: 1.0.0

import asyncio
import re
import logging
from datetime import datetime, timedelta

from telethon import events
from telethon.tl.types import Message

from .. import loader, utils

logger = logging.getLogger(__name__)

@loader.tds
class AnyDeckAutoMod(loader.Module):
    """Модуль для автоматизации @anydeck_bot"""

    strings = {
        "name": "AnyDeckAuto",
        "started": "<emoji document_id=5312383351217201533>✅</emoji> <b>Автоматизация запущена!</b>\nЯ буду следить за ареной и картами.",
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
                # 1. Проверяем арену
                if not self.arena_waiting:
                    logger.info("Checking Arena...")
                    await self.check_arena()

                # 2. Проверяем карты
                if not self.card_waiting:
                    logger.info("Checking Cards...")
                    await self.check_card()

                await asyncio.sleep(10) # Проверка каждые 10 секунд, если нет активных таймеров
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in main loop: {e}")
                await asyncio.sleep(30)

    async def check_arena(self):
        """Имитация нажатий для арены"""
        # Отправляем "Меню"
        await self.client.send_message(self.bot_username, "Меню")
        await asyncio.sleep(2) # Ждем ответа
        
        # Отправляем "Арена" (можно отправить текст или нажать на кнопку)
        # Предполагаем, что бот понимает текстовые команды
        await self.client.send_message(self.bot_username, "Арена")
        await asyncio.sleep(2)
        
        # Отправляем "Найти противника"
        await self.client.send_message(self.bot_username, "Найти противника")
        
        self.arena_waiting = True # Ждем ответа от бота (таймер или бой)

    async def check_card(self):
        """Получение бесплатной карты"""
        await self.client.send_message(self.bot_username, "Получить карту")
        self.card_waiting = True # Ждем ответа от бота (таймер или карта)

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
            # Пытаемся найти время
            time_match = re.search(r'(\d+ч\.\s*\d+м\.\s*\d+с\.|\d+м\.\s*\d+с\.|\d+с\.)', text)
            if time_match:
                seconds = self.parse_time_to_seconds(time_match.group(1))
                logger.info(f"Arena cooldown detected: {seconds} seconds.")
                
                # Ставим таймер и запускаем бой
                asyncio.create_task(self.arena_timer(seconds))
            else:
                # Если бот не прислал таймер, возможно, бой уже начался (нужно нажать кнопку).
                # Здесь можно добавить логику нажатия на кнопку "В бой" если она есть.
                # Если боя нет и таймера нет, пробуем снова через минуту.
                asyncio.create_task(self.retry_arena())

        # Обработка таймера Карт
        if self.card_waiting and ("получить карту" in text or "возвращайся через" in text or "следующая карта" in text):
            self.card_waiting = False
            time_match = re.search(r'(\d+ч\.\s*\d+м\.\s*\d+с\.|\d+м\.\s*\d+с\.|\d+с\.)', text)
            if time_match:
                seconds = self.parse_time_to_seconds(time_match.group(1))
                logger.info(f"Card cooldown detected: {seconds} seconds.")
                asyncio.create_task(self.card_timer(seconds))
            else:
                # Если карта успешно получена (нет таймера), ставим стандартный таймер на 2 часа
                logger.info("Card received! Setting timer for 2 hours.")
                asyncio.create_task(self.card_timer(7200))

    async def arena_timer(self, seconds):
        logger.info(f"Arena timer started for {seconds}s")
        await asyncio.sleep(seconds + 5) # +5 сек запаса
        if self.is_running:
            logger.info("Arena timer finished, starting fight.")
            await self.check_arena()

    async def card_timer(self, seconds):
        logger.info(f"Card timer started for {seconds}s")
        await asyncio.sleep(seconds + 5)
        if self.is_running:
            logger.info("Card timer finished, getting card.")
            await self.check_card()

    async def retry_arena(self):
        await asyncio.sleep(60)
        if self.is_running and not self.arena_waiting:
            await self.check_arena()
