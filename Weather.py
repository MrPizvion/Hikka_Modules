from .. import loader, utils
import aiohttp
import datetime
import logging
import asyncio

logger = logging.getLogger(__name__)

# requires: aiohttp

@loader.tds
class WeatherMod(loader.Module):
    """⚡ Погода (простой текстовый вывод)"""

    strings = {
        "name": "Weather",
        "no_city": "❌ Укажи город\nПример: .weather Москва",
        "not_found": "❌ Город {} не найден",
        "no_key": "🔑 Нужен API-ключ OpenWeather\nПолучить: openweathermap.org → API keys\nУказать: .config Weather api_key КЛЮЧ",
        "loading": "🔄 Получаю погоду...",
        "error": "💥 Ошибка: {}",
        "help": """⚡ Weather
.w город — погода
.setcity город — сохранить город
.myweather — погода для сохранённого"""
    }

    strings_ru = strings

    city_cache = {}

    def __init__(self):
        self.config = loader.ModuleConfig(
            loader.ConfigValue(
                "api_key",
                "",
                "API-ключ OpenWeatherMap: https://home.openweathermap.org/api_keys",
                validator=loader.validators.Hidden(),
            ),
            loader.ConfigValue(
                "default_city",
                None,
                "🌆 Город по умолчанию",
                validator=loader.validators.String()
            )
        )

    async def client_ready(self, client, db):
        self.client = client
        self.db = db
        self.city_cache = self.db.get("Weather", "city_cache", {})

    async def weathercmd(self, message):
        """<город> — Показать погоду"""
        args = utils.get_args_raw(message)
        if not args:
            await utils.answer(message, self.strings("no_city"))
            return
        await self._fast_weather(message, args.strip())

    async def wcmd(self, message):
        """<город> — Быстрая погода"""
        args = utils.get_args_raw(message)
        if not args:
            if self.config["default_city"]:
                await self._fast_weather(message, self.config["default_city"])
            else:
                await utils.answer(message, self.strings("no_city"))
        else:
            await self._fast_weather(message, args.strip())

    async def setcitycmd(self, message):
        """<город> — Сохранить город"""
        args = utils.get_args_raw(message)
        if not args:
            await utils.answer(message, "❌ Укажи город")
            return
        self.config["default_city"] = args.strip()
        await utils.answer(message, f"✅ Сохранено: {args.strip()}")

    async def myweathercmd(self, message):
        """Погода для сохранённого города"""
        if not self.config["default_city"]:
            await utils.answer(message, "❌ Сначала .setcity")
            return
        await self._fast_weather(message, self.config["default_city"])

    async def weatherhelpcmd(self, message):
        """Помощь"""
        await utils.answer(message, self.strings("help"))

    @staticmethod
    def _emoji(wid):
        if wid // 100 == 2:
            return "⛈️"
        if wid // 100 == 3:
            return "🌧️"
        if wid // 100 == 5:
            return "🌦️" if wid == 500 else "🌧️"
        if wid // 100 == 6:
            return "❄️"
        if wid // 100 == 7:
            return "🌫️"
        if wid == 800:
            return "☀️"
        if wid == 801:
            return "⛅"
        return "☁️"

    async def _fast_weather(self, message, city: str):
        api_key = (self.config["api_key"] or "").strip()
        if not api_key:
            await utils.answer(message, self.strings("no_key"))
            return

        msg = await utils.answer(message, self.strings("loading"))

        try:
            cache_key = city.lower().strip()
            if cache_key in self.city_cache:
                lat, lon, city_name, country = self.city_cache[cache_key]
            else:
                geo_url = f"http://api.openweathermap.org/geo/1.0/direct?q={city}&limit=1&appid={api_key}"
                async with aiohttp.ClientSession() as session:
                    async with session.get(geo_url, timeout=5) as resp:
                        if resp.status != 200:
                            await utils.answer(msg, self.strings("not_found").format(city))
                            return
                        geo_data = await resp.json()
                        if not geo_data:
                            await utils.answer(msg, self.strings("not_found").format(city))
                            return
                        lat = geo_data[0]["lat"]
                        lon = geo_data[0]["lon"]
                        city_name = geo_data[0]["name"]
                        country = geo_data[0].get("country", "")
                        self.city_cache[cache_key] = (lat, lon, city_name, country)
                        self.db.set("Weather", "city_cache", self.city_cache)

            weather_url = (
                f"https://api.openweathermap.org/data/2.5/weather"
                f"?lat={lat}&lon={lon}&appid={api_key}&units=metric&lang=ru"
            )
            forecast_url = (
                f"https://api.openweathermap.org/data/2.5/forecast"
                f"?lat={lat}&lon={lon}&appid={api_key}&units=metric&lang=ru&cnt=8"
            )

            async with aiohttp.ClientSession() as session:
                weather_resp, forecast_resp = await asyncio.gather(
                    session.get(weather_url, timeout=5),
                    session.get(forecast_url, timeout=5),
                )
                weather = await weather_resp.json()
                forecast_data = await forecast_resp.json()

            wid = weather["weather"][0]["id"]
            emoji = self._emoji(wid)
            desc = weather["weather"][0]["description"].capitalize()

            sunrise = datetime.datetime.fromtimestamp(weather["sys"]["sunrise"]).strftime("%H:%M")
            sunset = datetime.datetime.fromtimestamp(weather["sys"]["sunset"]).strftime("%H:%M")

            lines = [
                f"{emoji} Погода — {city_name.upper()}" + (f", {country}" if country else ""),
                "",
                f"🌡️ Температура: {round(weather['main']['temp'])}°C (ощущается {round(weather['main']['feels_like'])}°C)",
                f"☁️ Состояние: {desc}",
                f"💧 Влажность: {weather['main']['humidity']}%",
                f"💨 Ветер: {round(weather['wind']['speed'], 1)} м/с",
                f"🌅 Восход: {sunrise} • 🌇 Закат: {sunset}",
            ]

            # Прогноз на 3 дня
            forecast_lines = []
            seen = set()
            for item in forecast_data.get("list", [])[:8]:
                date = datetime.datetime.fromtimestamp(item["dt"]).strftime("%d.%m")
                if date not in seen and len(forecast_lines) < 3:
                    seen.add(date)
                    e = self._emoji(item["weather"][0]["id"])
                    forecast_lines.append(
                        f"{e} {date}: {round(item['main']['temp_min'])}°C…{round(item['main']['temp_max'])}°C, "
                        f"{item['weather'][0]['description']}"
                    )

            if forecast_lines:
                lines.append("")
                lines.append("📅 Прогноз:")
                lines.extend(forecast_lines)

            await utils.answer(msg, "\n".join(lines))

        except asyncio.TimeoutError:
            await utils.answer(msg, "⏱️ Таймаут. Попробуй ещё.")
        except Exception as e:
            logger.exception(f"Weather error: {e}")
            await utils.answer(msg, self.strings("error").format(str(e)))
