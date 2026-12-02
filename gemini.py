# meta developer: @your_username
# scope: hikka_only
# requires: google-generativeai
from .. import loader, utils
import google.generativeai as genai

@loader.tds
class GeminiMod(loader.Module):
    """Общение с Google Gemini через API"""
    strings = {
        "name": "Gemini",
        "no_key": "❌ <b>Ключ не установлен!</b>\nНастройте его: <code>.config Gemini</code>",
        "processing": "⏳ <i>Gemini думает...</i>",
        "error": "❌ <b>Ошибка:</b> <code>{}</code>",
    }

    def __init__(self):
        self.config = loader.ModuleConfig(
            loader.ConfigValue(
                "api_key",
                "",
                "API ключ Google Gemini (aistudio.google.com/apikey)",
                validator=loader.validators.String(),
            ),
            loader.ConfigValue(
                "model",
                "gemini-1.5-flash",
                "Модель (gemini-1.5-flash / gemini-1.5-pro)",
                validator=loader.validators.String(),
            ),
        )

    async def client_ready(self, client, db):
        self.client = client

    @loader.command()
    async def geminicmd(self, message):
        """<текст> - Спросить у Gemini"""
        key = self.config["api_key"]
        if not key:
            await utils.answer(message, self.strings("no_key"))
            return

        prompt = utils.get_args_raw(message)
        if not prompt:
            await utils.answer(message, "❌ Напишите вопрос после команды.")
            return

        await utils.answer(message, self.strings("processing"))

        try:
            genai.configure(api_key=key)
            model = genai.GenerativeModel(self.config["model"])
            
            # SDK синхронный, поэтому выносим в поток, чтобы не вешать бота
            import asyncio
            response = await asyncio.to_thread(model.generate_content, prompt)
            
            # Разбиваем длинный ответ (лимит телеграма 4096)
            text = response.text
            if len(text) > 4000:
                for i in range(0, len(text), 4000):
                    await utils.answer(message, text[i:i+4000])
            else:
                await utils.answer(message, text)

        except Exception as e:
            await utils.answer(message, self.strings("error").format(str(e)))
